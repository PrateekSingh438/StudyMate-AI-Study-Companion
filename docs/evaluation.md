# Evaluation

StudyMate measures retrieval on a labeled question set and keeps the published numbers reproducible offline. This page covers what is measured, the results, how to reproduce them and the known limits of the evidence.

## Retrieval benchmark

The dataset ([`backend/app/eval/dataset.json`](../backend/app/eval/dataset.json)) has 86 questions over 18 synthetic course documents. Each question has exactly one expected source file. Metrics are computed at k = 3.

| Configuration | Hit@3 | MRR@3 |
| --- | ---: | ---: |
| Dense only, 120-word chunks | .872 | .734 |
| Dense + rerank, 120-word chunks | .988 | .959 |
| Dense only, 220-word chunks | .919 | .731 |
| Dense + rerank, 220-word chunks | .977 | .917 |
| **Production: SQL hybrid + rerank, 220-word chunks** | **.977** | **.917** |

The production row runs the application's own retriever against PostgreSQL: exact cosine distance, English full-text search, reciprocal rank fusion (constant 60), up to 40 candidates, the MiniLM cross-encoder, a −8 score floor, a 0.8 Jaccard diversity threshold and five output slots. All 86 questions had their labeled file in the fused candidate pool. The two questions that missed the top three were retrieved at ranks four and five.

**Takeaway:** the cross-encoder is the highest-leverage stage. It lifts MRR from about .73 to .92–.96 in every configuration.

The rendered version, including per-question ranks, is the [benchmark page](https://www.studymate.net.in/benchmark), built from [`results-v1.json`](../frontend/app/benchmark/results-v1.json).

### Reading the metrics

- **Hit@3** counts questions whose expected file appears in ranks 1–3.
- **MRR@3** averages 1/rank for those hits and 0 for misses.
- Ranks are one-based. Zero means the file was absent within the cutoff.

### Reproduce

Run the SQL suite against a disposable pgvector database. Never point it at a shared database, because each run creates and drops its own schema.

```sh
docker run --rm -d --name studymate-test -p 127.0.0.1:55432:5432 \
  -e POSTGRES_DB=studymate_test -e POSTGRES_PASSWORD=offline-test-only pgvector/pgvector:pg16
export STUDYMATE_TEST_POSTGRES_URL=postgresql://postgres:offline-test-only@127.0.0.1:55432/studymate_test

cd backend
python -m pytest -q -m retrieval
python -m app.eval.run_eval --suite historical --offline
python -m app.eval.run_eval --suite hybrid --offline
```

Offline mode disables dotenv and every model provider and needs the embedding and reranking models in the local cache. Each run writes a commit-labelled JSON report and checks hashes of the corpus, labels and the frozen chunking and diversity code. `python -m app.eval.promote` refuses to overwrite the published v1 snapshot, so a new result needs a new version. `npm test` in `frontend/` then checks the published file's input hashes, schema, recalculated scores and thresholds.

### Limits of this evidence

- One small synthetic course. Most files fit in a single chunk at 220 words, so the suite has little power to detect first-stage regressions.
- Labels have not been independently reviewed. Intervals are descriptive.
- Timings exclude model loading, generation and verification. On one Windows CPU, search plus rerank took 2.37 s median and 2.62 s p95.

## Multi-hop experiment

An optional LangGraph planner for comparison and dependent questions was tested against simpler controls on 18 development cases and 180 held-out synthetic cases. Seeded runs used real embeddings, reranking and pgvector, with an extractive mock in place of the language model.

| Arm | Complex tasks completed |
| --- | ---: |
| C: deterministic split with static queries | 87/95 |
| M: direct multi-search with dependent terms | 91/95 |
| D: LangGraph planner | 91/95 |

The graph beat the static split by 4.21 points (95 % interval 1.09–7.22), short of the ten-point bar set for promotion, and tied the simpler multi-search control. It stays disabled by default.

## Automated tests

| Suite | Command (from `backend/` unless noted) |
| --- | --- |
| Fast unit and contract tests | `python -m pytest -q -m fast` |
| PostgreSQL integration | `python -m pytest -q -m postgres` (needs `STUDYMATE_TEST_POSTGRES_URL`) |
| Storage and jobs | `python -m pytest -q -m "storage or jobs"` (set `STUDYMATE_TEST_AZURITE=1` for the emulator tests) |
| Frontend | `npm run lint`, `npx tsc --noEmit`, `npm test`, `npm run test:e2e` in `frontend/` |

CI runs these suites on every push, together with Bicep compilation, Compose validation and both Docker builds with an offline model and import check.
