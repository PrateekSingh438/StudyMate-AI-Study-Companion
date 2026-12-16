# Retrieval benchmark and index compatibility

## Reproduce locally

Use a clean Phase 2 checkout and the [disposable pgvector setup](phase-1.md#reproduce-locally). Keep the test URL in the same shell. The SQL suite requires the database named `studymate_test` on 127.0.0.1. Each run creates and drops its own schema. Only use a dedicated, empty database with the vector extension. The benchmark does not read application uploads.

Install the Phase 1 test dependencies and the full backend requirements. Both snapshots in [providers.py](../backend/app/rag/providers.py) must already be cached. Run from `backend/`.

```sh
python -m pytest -q -m retrieval
python -m app.eval.windows
python -m app.eval.run_eval --suite historical --offline
python -m app.eval.run_eval --suite hybrid --offline
```

The CLI requires offline mode, disables dotenv and Groq and writes exclusive, commit-labeled JSON files. It checks hashes of the normalized corpus, labels and frozen chunking and diversity code. Keep the old local results.json intact. Check the commit, revisions, thresholds, counts, failure IDs and ranks before promotion. The initial snapshot was created with `python -m app.eval.promote HISTORICAL_FILE HYBRID_FILE`. It refuses to replace v1. Version future snapshots separately and update the page and tests together. From frontend run `npm test` for input hashes, schema, recalculated scores and thresholds.

## Reading the results

The [artifact](../frontend/app/benchmark/results-v1.json) records one-based ranks in dataset order. Zero means absent within the recorded cutoff. The 86 examples have a single expected **file** each, with one synthetic page for each of 18 files. Human review is pending. Hit@3 counts ranks 1–3. MRR@3 averages their reciprocal, with zero for misses. Legacy recall divides retrieved gold chunks by the smaller of three or all gold chunks. Precision divides gold chunks by returned chunks. At 220 words each file has one chunk, so legacy recall equals hit rate.

| Adapter | Words | Rerank | Hit@3 | MRR@3 |
| --- | --- | --- | --- | --- |
| Exact dense | 120 | Off | .872 | .734 |
| Exact dense | 120 | On | .988 | .959 |
| Exact dense | 220 | Off | .919 | .731 |
| Exact dense | 220 | On | .977 | .917 |
| SQL hybrid | 220 | On | .977 | .917 |

The SQL run calls the application retriever. It uses filtered exact cosine distance for this small course, English full-text search, reciprocal rank fusion with constant 60, up to 40 candidates, MiniLM, a −8 floor, Jaccard threshold .8 and five output slots. The independent NumPy reference uses the same SQL rows. Candidate recall counts questions with the labeled file in the fused pool. All 86 passed. All 18 chunks fit, so this test has little power to detect first-stage regressions. No queries failed or returned empty results. Cases 12 (quicksort) and 46 (hash chaining) ranked fourth and fifth. Both were retrieved by rank five.

The Phase 1 selection replay shares reranker scores after checking identical chunks, query budgets and exhaustive candidate membership. No selected file ranks changed. This isolates selection behavior. It cannot compare independent Phase 1 SQL latency or establish a hybrid lift. Reranked top-three ranks match the frozen 220-word run. The original published aggregates had no per-query log to compare with the reproduction.

One Windows CPU run used Python 3.12.7, sentence-transformers 5.5.1, torch 2.12.0 and two OpenMP threads. SQL search including reranking took 2.58 s for the first query after indexing and 2.37/2.62 s median/p95 for 85 subsequent queries. Other local work overlapped. Timings exclude model loading, reference calculation, routing, rewrites, generation and verification. Wilson 95% intervals are descriptive per question. One course cannot support course-level inference. No judge, live generation, cold-start or browser latency was measured.

A separate seeded PostgreSQL stress test compares 20 queries across two courses of 1,200 synthetic vectors each. It verifies a forced HNSW plan with EXPLAIN ANALYZE. Mean exact top-40 overlap was .86625 forced and 1.0 through the application in one run. The planner can choose an exact plan. Short approximate pools get an exact retry. Index construction can vary. This test measures neighbor overlap independently of file relevance.

## Compatibility and rollback

Alembic `002_evidence` assigns an immutable document source ID and defaults existing rows to index 1. A retry builds version 2 before publishing under the existing lease. A transaction replaces only version 2 and changes the active pointer and count together. No bulk reindex runs. New uploads start with version 2 on successful publication. Both indexes occupy space until document deletion.

To roll back an upgraded document under Phase 2, pause builds, verify the retained version 1 rows against the same document and course, then transactionally restore `documents.active_index = 1` and `num_chunks` to their version 1 count. Never switch a new document with no prior index. For a full application rollback restore the matching pre-migration backup. Phase 1 readers cannot filter shadow rows. No destructive downgrade is supplied.

Saved citations retain the legacy array plus source version, index version and chunk number. Versioned message evidence stores exam links. Legacy and deleted sources keep the saved excerpt and cannot open an unverified preview. Deleting a document does not erase excerpts already saved in the conversation. Delete the conversation to remove those messages. The verifier checks attribution, permits one revision and rechecks it. Unavailable evidence cannot confer a passing badge. Human claim-level precision remains unmeasured.
