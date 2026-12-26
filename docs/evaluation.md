# Evaluation

StudyMate is measured on QASPER, a public benchmark of questions about real research papers. QASPER measures both retrieval and the answers students see. A small synthetic benchmark stays as an offline regression check. This page covers what is measured, the results, how to reproduce them and the known limits of the evidence.

## Summary

| Finding | Evidence |
| --- | --- |
| Hybrid search finds the evidence well | Hit@5 .798 without the reranker, on 1,309 questions |
| The rerank score floor hurts on scientific text | It costs 7.6 points of Hit@5 (paired interval 6.2–9.1). Production scores .717. |
| When StudyMate answers, it is mostly right | 214 correct, 50 partly correct and 33 wrong, of 297 answers |
| Refusals are the main loss | 83 of 350 answerable questions got no answer. For 37 of them, the evidence was among the sources shown. |
| The answer check confirms support, not correctness | It passed all 33 wrong answers |
| Answers are quick on the free tier | 4.6 s median to a checked answer, 9.4 s at the 95th percentile |

The next change is to retune or remove the score floor, choosing the value on QASPER's development split.

## QASPER benchmark

[QASPER](https://huggingface.co/datasets/allenai/qasper) (Dasigi et al., NAACL 2021; CC BY 4.0) has 1,451 test questions about 416 NLP papers.

- The questions were asked by people who had read only a paper's title and abstract.
- Other experts answered them from the full text and marked the evidence paragraphs, or marked a question unanswerable.
- Most questions have two or three independent annotations. Every score below counts the annotation that best fits the prediction, as the official evaluator does.

### Setup

- **One course per paper.** Each test paper is uploaded as one PDF to its own course. It goes through the real upload, PDF parsing, chunking, embedding and indexing code, into PostgreSQL with pgvector.
  - The PDFs are printed by headless Edge from the dataset's text: title, abstract, sections, paragraphs, and figure and table captions.
  - The PDF reader gets back every word for 398 of 416 papers. The worst loses 0.9 %, all of it Arabic or Chinese example text.
  - The 416 papers produced 9,697 chunks, a median of 22 a paper.
- **Production settings.** The API runs locally with the production image's settings:
  - default retrieval settings and two model threads;
  - the production tokenizer vocabulary;
  - 24 model requests and 8,000 tokens a minute.

  Each question starts in an empty one-minute window, as a lone student's question would.
- **Evidence matching.** Retrieved chunks are mapped back to the dataset's paragraphs. A chunk covers a paragraph when they share at least half of the paragraph's word trigrams, or half of the chunk's. Evidence in tables, figures and section headings is left out of the retrieval scores.

### Retrieval: all 1,309 questions with text evidence

| Configuration | Hit@1 | Hit@5 | Recall@5 | MRR@5 |
| --- | ---: | ---: | ---: | ---: |
| **Production: hybrid search, cross-encoder rerank, score floor** | **.346** | **.717** | **.661** | **.485** |
| Production without the score floor | .354 | .794 | .733 | .515 |
| Hybrid search, no rerank | .372 | .798 | .744 | .528 |
| Dense search only | .349 | .752 | .698 | .496 |
| PostgreSQL full-text search only | .288 | .765 | .705 | .463 |

- **Hit@5**: a gold evidence paragraph is among the five chunks returned. **Recall@5**: the share of an annotator's evidence paragraphs covered. **MRR@5**: 1/rank of the first chunk with evidence.
- 95 % intervals for Hit@5: production .692–.741, hybrid without rerank .774–.820, production without the floor .771–.816.
- The production row is exactly what the agent's search tool calls: 40 candidates, the MiniLM cross-encoder, a −8 score floor, a 0.8 diversity threshold and five results.

**Takeaway: on real papers, the rerank score floor makes retrieval worse.**

- **Production trails simpler configurations.** Hybrid search without the reranker finds evidence for 8 points more questions than production, and its recall is 8.3 points higher (paired 95 % interval 6.1–10.6). Even plain full-text search beats production.
- **The floor is the cause.** Running production with only the floor turned off recovers almost all of it: Hit@5 .794 and recall .733. The floor alone costs 7.6 points of Hit@5 (paired interval 6.2–9.1).
- **Why.** The MiniLM cross-encoder (`ms-marco-MiniLM-L-6-v2`) was trained on web search queries. It scores many relevant scientific paragraphs below −8, so the floor cuts the five sources short for 402 of the 1,309 questions and leaves none for 4.9 %.
- **The reranker adds little here.** Without the floor, its order is no better than hybrid search's (1.8 points lower at Hit@1, interval −1.0 to 4.7), and it costs about two seconds a question on a CPU.
- **This reverses the synthetic benchmark below,** which is too easy to show it.

The 40-candidate pool holds the whole paper for 396 of the 416 papers. Once the reranker runs, dense and hybrid first stages therefore give the same results (identical on all but one question). A new floor, or dropping the reranker, should be chosen on QASPER's development split, not on these test questions.

### Answers: one random question from each test paper

**Sampling.** The papers are asked in one fixed random order, one random question each.

- The first 100 papers were drawn with seed 438: 84 answerable questions, 11 where annotators disagree on whether the paper answers them, and 5 unanswerable, the same mix as the whole test set.
- The other 316 papers follow in their own seeded order (`438:extend`), with the same mix (266, 33 and 17).
- The combined order is one random permutation of the 416 papers, so the first *n* questions are always one random question from each of *n* random papers.

The sample grew by a few dozen questions a day on Groq's free tier, which allows GPT-OSS 120B 100 requests a day. It reached all 416 papers on 26 December 2026.

**Procedure.** Each question goes through the chat endpoint in a fresh conversation: route, search, draft, check and, if the check fails, revise. Production offers two models:

- GPT-OSS 120B answered all 416 questions between 20 and 26 December 2026.
- GPT-OSS 20B, the production default, answered the same questions in the same order until its daily quota ran out.

**Re-asked questions.** A question that failed with an error, or whose answer could not be checked, was asked again on a later run, and the new answer replaced the old one. 14 questions were asked again:

- 7 after a failure that produced no answer: search timeouts on a busy CPU or a cold reranker, the models still loading, the laptop going into standby, and a draft timeout as Groq's daily quota ran out.
- 7 after an unavailable check, one of them twice.

A re-asked answer can differ: one answer graded correct with an unavailable check became a refusal when asked again.

**App versions.** A run measures one version of the app. The harness records the last commit that changed `backend/app` (outside `app/eval`). It refuses to add answers after a later change, unless the change is recorded with a reason it cannot alter answers.

| Answers | Commit | Change accepted because |
| ---: | --- | --- |
| First 91 | `a96c5a8` | (starting version) |
| Next 30 | `d7b34bf` | It added personal API keys. With no personal key set, the free tier sends Groq the same requests. |
| Next 27 | `82dcecb` | It removed the unused multi-hop planner and fixed bugs off the answer path. Retrieval, drafting and the check are unchanged; only how a failing or slow turn ends changed. |
| Other 268 | `c242b0c` | It changed only sign-in. |

A change that can alter answers, such as a new score floor, starts a new run.

| | GPT-OSS 120B | GPT-OSS 20B (default) |
| --- | ---: | ---: |
| Questions scored | 416 | 13 |
| Grades: correct / partial / incorrect | 251 / 50 / 115 | 5 / 3 / 5 |
| Grade score (95 % interval) | .66 (.62–.71) | .50 (.27–.73) |
| Official answer F1 (95 % interval) | .27 (.24–.29) | .15 (.08–.24) |
| Official evidence F1, all evidence (text paragraphs only) | .35 (.40) | .32 (.40) |
| Answerable questions refused | 83 of 350 (24 %), 2 of them withheld | 2 of 12 |
| Unanswerable questions refused | 19 of 22 | none in the 13 |
| Answers that passed the check | 297 of 297 | 10 of 11 |
| Gold evidence among the sources shown (Hit@5) | .75 | .75 |
| Time to first token, median | 3.7 s | 3.2 s |
| Time to the checked answer, median / 95th percentile | 4.6 s / 9.4 s | 3.9 s / 4.9 s |
| Model tokens per question, mean | 2,890 | 2,997 |

The 251 correct grades are 214 answers and 37 refusals that were right to refuse, graded by rule (below).

**How answers are graded**

- **Grades.**
  - Qwen 3.8 27B on Groq, a different model family from the GPT-OSS models that answer, compares each answer with all the references and grades it correct, partial or incorrect. The grade score counts partial as half.
  - A refusal is graded by rule: correct only when an annotator found the question unanswerable.
  - The grader is strict. It sometimes marks an answer partial for missing items that only another annotator listed.
  - It has not been validated against people; `judge-review.csv` lists 25 graded answers for a hand check.
  - Qwen and Gemini 3.6 Flash both graded 5 answers before Gemini's free quota of 20 requests a day ran out. They agreed on 3. Both disagreements were Gemini's "correct" against Qwen's "partial".
- **Official F1.**
  - The official QASPER evaluator runs unchanged. It compares the answer's words with the references after removing citation tags, markdown, and typographic dashes and spaces. A refusal counts as "Unanswerable".
  - Evidence F1 uses the paragraphs behind the cited sources.
  - StudyMate answers in full sentences, so a right answer to a yes/no or short factual question scores low. GPT-OSS 120B's mean F1 is .25 on extractive questions and .03 on yes/no questions.
  - The official fine-tuned LED baseline reports .336 answer F1 and .394 evidence F1 (33.63 and 39.37 on the dataset card's 0–100 scale). It was trained on QASPER to output short spans, so its numbers give context, not a head-to-head comparison.

**What the 120B run shows**

- **When StudyMate answers, it is mostly right.** Of its 297 answers, 214 are correct, 50 partly correct and 33 wrong.
- **Refusals are the main loss.** 83 of 350 answerable questions got no answer.
  - 81 got "I couldn't find this in your uploaded documents".
  - 2 answers failed the check, failed again after revision and were withheld.
  - For 37 of the 83, the gold evidence was among the sources shown to the model, so the model, not retrieval, declined.
  - Yes/no questions (24 of 47 unanswered) and questions with long free-form answers (31 of 96) go unanswered most, against 28 of 207 extractive ones. A "No" in QASPER often has no passage that states it, and StudyMate is told to refuse when its sources don't contain the answer.
- **The check confirms support, not correctness.** It passed all 297 answers shown, including the 33 wrong ones. Those were supported by the cited text but answered a different question or missed the point.
- **The two models can't be ranked from this run.** On the 13 questions both models were scored on, 120B scored .58 and 20B .50, far inside the noise of 13 questions.

### Limits of this evidence

- **Sample size.** 416 questions (297 answered, the rest refused or withheld) still leave an interval of about ±.04 on the 120B grade score. The 13 questions on 20B say little. Only 22 of the 416 are unanswerable by every annotator, so the refusal rate on unanswerable questions says little too.
- **Clean PDFs.** The PDFs are printed from clean text. Real papers have two columns, equations and table bodies, which make PDF parsing harder.
- **No competing documents.** Each course holds one paper, so no other document competes for retrieval.
- **One grader.** One automated grader, not checked against people.
- **Questions as asked.** Retrieval is scored on the student's question as asked. The agent can rewrite a question that finds nothing.
- **Rough times.** Times were measured on one Windows laptop, with Groq's free tier serving the models. For the first 91 questions, indexing and the retrieval benchmark shared the CPU, and other work slowed the 22 December batch. Daily medians ranged from 3.9 s to 7.7 s, for reasons not looked into.

### Reproduce

The harness is [`qasper.py`](../backend/app/eval/qasper.py). It talks only to a local API and database, and its docstring has the exact API settings.

> Without the production tokenizer vocabulary (`TIKTOKEN_CACHE_DIR`), the app counts bytes as tokens and clips each source to about 55 words before drafting. An early run without it refused far more questions and was discarded.

```sh
cd backend
python -m app.eval.qasper download      # test split and official evaluator, checked by SHA-256
python -m app.eval.qasper prepare       # PDFs and the fixed question order
export QASPER_DATABASE_URL=postgresql://...@127.0.0.1:5433/qasper   # local pgvector only
python -m app.eval.qasper ingest --api http://127.0.0.1:8010
python -m app.eval.qasper retrieval
python -m app.eval.qasper answer --api http://127.0.0.1:8010 --model openai/gpt-oss-120b --max 30
python -m app.eval.qasper judge
python -m app.eval.qasper score
python -m app.eval.qasper report        # writes app/eval/qasper-v1.json
python -m app.eval.qasper status        # how far each run has got
```

To grow the sample, repeat `answer`, `judge`, `score` and `report` on later days. `answer` picks up at the first unanswered question. A sample made before the extension existed gets it from `python -m app.eval.qasper grow`, which leaves the first 100 questions as they are.

The published numbers are in [`qasper-v1.json`](../backend/app/eval/qasper-v1.json): settings, commit, summaries and per-question scores, with no paper text.

## Synthetic retrieval benchmark

The dataset ([`backend/app/eval/dataset.json`](../backend/app/eval/dataset.json)) has 86 questions over 18 synthetic course documents. Each question has exactly one expected source file. Metrics are computed at k = 3.

| Configuration | Hit@3 | MRR@3 |
| --- | ---: | ---: |
| Dense only, 120-word chunks | .872 | .734 |
| Dense + rerank, 120-word chunks | .988 | .959 |
| Dense only, 220-word chunks | .919 | .731 |
| Dense + rerank, 220-word chunks | .977 | .917 |
| **Production: SQL hybrid + rerank, 220-word chunks** | **.977** | **.917** |

The production row runs the application's own retriever against PostgreSQL:

- exact cosine distance and English full-text search;
- reciprocal rank fusion (constant 60), up to 40 candidates;
- the MiniLM cross-encoder, a −8 score floor, a 0.8 Jaccard diversity threshold and five output slots.

All 86 questions had their labeled file in the fused candidate pool. The two questions that missed the top three were retrieved at ranks four and five.

**Takeaway:** against dense search alone, the cross-encoder is the highest-leverage stage. It lifts MRR from about .73 to .92–.96 in every configuration.

### Word-overlap baseline

The same questions were ranked by IDF-weighted word overlap, with no embeddings, chunking or reranking ([`lexical.py`](../backend/app/eval/lexical.py), `python -m app.eval.lexical`):

| Configuration | Hit@3 | MRR@3 |
| --- | ---: | ---: |
| Word overlap, whole documents | 1.000 | .963 |

It puts the labeled file first for 80 of 86 questions and in the top three for all of them, better than the production pipeline. The questions share distinctive words with their documents, and every document is a single chunk, so this set cannot tell retrieval methods apart. It is useful as a regression check only. A test pins the baseline result, so a change to the dataset has to update this page.

The rendered version, including per-question ranks, is the [benchmark page](https://www.studymate.net.in/benchmark), built from [`results-v1.json`](../frontend/app/benchmark/results-v1.json).

### Reading the metrics

- **Hit@3** counts questions whose expected file appears in ranks 1–3.
- **MRR@3** averages 1/rank for those hits and 0 for misses.
- Ranks are one-based. Zero means the file was absent within the cutoff.

### Reproduce

Run the SQL suite against a disposable pgvector database. Never point it at a shared database: each run creates and drops its own schema.

```sh
docker run --rm -d --name studymate-test -p 127.0.0.1:55432:5432 \
  -e POSTGRES_DB=studymate_test -e POSTGRES_PASSWORD=offline-test-only pgvector/pgvector:pg16
export STUDYMATE_TEST_POSTGRES_URL=postgresql://postgres:offline-test-only@127.0.0.1:55432/studymate_test

cd backend
python -m pytest -q -m retrieval
python -m app.eval.run_eval --suite historical --offline
python -m app.eval.run_eval --suite hybrid --offline
```

- Offline mode disables dotenv and every model provider, and needs the embedding and reranking models in the local cache.
- Each run writes a commit-labelled JSON report and checks hashes of the corpus, the labels, and the frozen chunking and diversity code.
- `python -m app.eval.promote` refuses to overwrite the published v1 snapshot, so a new result needs a new version.
- `npm test` in `frontend/` then checks the published file's input hashes, schema, recalculated scores and thresholds.

### Limits of this evidence

- **Too small and too easy.** One small synthetic course. Every file is 169–210 words and fits in a single chunk at 220 words, so the suite has little power to detect first-stage regressions, and a word-overlap ranker outscores the pipeline.
- **Unreviewed labels.** All 86 labels are still marked `needs_human_review`. Intervals are descriptive.
- **Retrieval only.** Nothing here measures whether answers are correct, how often answerable questions are refused, or whether citations point at the right page.
- **Search time only.** The timings on the benchmark page cover search and rerank, not model loading, generation or the check. On one Windows CPU, search plus rerank took 2.37 s median and 2.62 s at the 95th percentile.

## Checking answers on your own course

To check answers on a real course, with questions you write yourself, use [`answers.py`](../backend/app/eval/answers.py). It sends each question through the live chat endpoint (route, search, draft, check, revise) in a fresh conversation, then deletes the conversation.

For each answer it records:

- whether it was answered, refused, withheld or failed;
- the check verdict, and whether it was revised;
- the cited pages;
- the time to the first token and to the end.

It reports:

- **False-refusal rate**: answerable questions that were refused or withheld.
- **Correct-refusal rate**: questions the notes cannot answer that were refused.
- **Failure rate**: runs that ended in an error or rate limit.
- **Cited-page hit rate**: answers citing at least one page listed as correct.
- **Latency**: median time to first token, and median and 95th-percentile total time.

Correctness needs a person: the CSV has an empty `grade` column to mark each answer correct, partly correct or wrong.

```sh
cd backend
export STUDYMATE_EMAIL=... STUDYMATE_PASSWORD=...    # or STUDYMATE_TOKEN
python -m app.eval.answers --api https://<api host> --kb <course id> \
  --questions app/eval/answers_template.jsonl --out answers.csv
```

The template has seven questions for the one-click sample course. A useful run needs about 50 questions from a real course, written by someone who knows the material: roughly 40 that the notes answer and 10 that they do not. Requests are paced 12 seconds apart, because a checked answer uses most of the free tier's 8,000 tokens a minute, and every run spends real model quota.

## Multi-hop experiment

A LangGraph planner for comparison and dependent questions, since removed, was tested against simpler controls on 18 development cases and 180 held-out synthetic cases. Seeded runs used real embeddings, reranking and pgvector, with an extractive mock in place of the language model.

| Arm | Complex tasks completed |
| --- | ---: |
| C: deterministic split with static queries | 87/95 |
| M: direct multi-search with dependent terms | 91/95 |
| D: LangGraph planner | 91/95 |

- The graph beat the static split by 4.21 points (95 % interval 1.09–7.22), short of the ten-point bar set for promotion, and tied the simpler multi-search control.
- M and D ran the same rule planner; D only dispatched its steps through LangGraph. The tie shows the graph added nothing.
- The planner was off for every production course and was removed in December 2026, together with this harness (`app/eval/paired.py`, still in the history at `b5d7acf`).

## Automated tests

| Suite | Command (from `backend/` unless noted) |
| --- | --- |
| Fast unit and contract tests | `python -m pytest -q -m fast` |
| PostgreSQL integration | `python -m pytest -q -m postgres` (needs `STUDYMATE_TEST_POSTGRES_URL`) |
| Storage and jobs | `python -m pytest -q -m "storage or jobs"` (set `STUDYMATE_TEST_AZURITE=1` for the emulator tests) |
| Frontend | `npm run lint`, `npx tsc --noEmit`, `npm test`, `npm run test:e2e` in `frontend/` |

CI runs these suites on every push, together with Bicep compilation, Compose validation and both Docker builds with an offline model and import check.
