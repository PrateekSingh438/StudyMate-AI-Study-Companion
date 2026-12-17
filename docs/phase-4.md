# Phase 4 | Multi-hop retrieval, recovery and live chat

**Experimental.** The default writer still runs the Phase 3 direct loop. Keep multi-hop off outside isolated trials. The benchmark below uses an extractive mock and synthetic courses. It cannot support release or product quality claims.

## Local setup and rollback

Start with the [Phase 1 disposable database](phase-1.md#reproduce-locally) and [Phase 3 environment](phase-3.md#offline-verification). Install requirements-test.txt and requirements.txt in the backend environment. Use separate synthetic credentials. Never pass a shared database to the test or evaluation commands.

1. Back up any existing local development database. Run `python -m alembic upgrade head` from backend before starting new writers. Revision `004_recovery` follows `003_chat_runs`. It adds a false-by-default course flag, a run generation and opaque thread mapping, and graph_checkpoints with indexed expiry and cascading deletion. There is no destructive downgrade. The existing conversation ID and ledger status constraint are unchanged.
2. For a PostgreSQL trial only, configure `CHECKPOINT_URL` with a direct psycopg3 connection string to **the same database and search path** as the API. Leave it empty to disable new checkpoint allocation. Use a plain postgresql URL, local loopback for tests and certificate verification for any future remote connection. The direct pool uses 0–2 connections, autocommit, dictionary rows and a two-second checkout. Account for this pool in addition to SQLAlchemy's 3+1. Alembic owns table creation. No request runs DDL.
3. Enable a single authorized synthetic course by binding its ID and owner to the statement below. Check one row changed. The request body cannot choose the flag, tool, user, effective course version, saver thread or budget.

```sql
UPDATE knowledge_bases SET graph_enabled = TRUE, multi_hop = TRUE
WHERE id = :kb_id AND owner_id = :owner_id;
```

4. Disable `multi_hop` to keep Phase 3 graph parity only. Set both flags false to return new turns to direct execution. The deterministic comparison controls are evaluation treatments. Leave the v2 endpoints, key and reader available while draining. Let admitted turns finish or cancel them by run ID. Wait for the resume window and sweeper before removing the direct pool. Restore a matching backup and compatible client/API pair for incompatible rollbacks. Study dialog validation is independent of the course flags.

## Execution and evidence

The server classifies comparisons and paper requests with bounded rules. There is no model-based planner. A validated ordered plan has one to three fixed-scope operations at depth one or two. Independent tasks run serially through the existing single CPU gate. The parallel limit of two is a ceiling. A dependent search accepts only a short noun from a recognized relation as query text. Retrieved text cannot choose an operation. The authorization check and SQL evidence round trip bind each page to its KB, source, active index and stored text.

The merge walks rank positions across facets, unifies stable chunk identities, records task ranks and assigns at most eight prompt slots. One deterministic reformulation is shared by all missing facets. Timeouts discard late search results. Missing evidence is identified separately from an empty search. Simple literal contradictions produce buffered excerpts with neutral verification. This detector does not cover general semantic disagreements. Malformed citations, uncovered facets and failed checks cannot produce a passing complex answer. Revisions re-enter validation. Prior messages, filenames and excerpts are untrusted data. No graph internals or model reasoning are sent to the browser.

| Limit | Simple | Complex |
| --- | ---: | ---: |
| Steps / nodes | 16 / 18 | 24 / 30 |
| Tasks / tools / searches | 1 / 7 / 3 | 3 / 12 / 5 |
| Candidates / context chunks | 40 / 5 | 40 / 8 |
| Calls / input per call | 4 / 2,200 | 6 / 3,200 |
| Completion sum / total tokens | 1,800 / 5,500 | 2,800 / 7,200 |
| Active server time including three seconds to publish | 40 s | 75 s |

The [shared budget](../backend/app/agent/budgets.py) and provider limiter charge attempts, allow one transient pre-token retry, hold checking capacity and keep uncertain reservations charged. A blocked native call can outlive cancellation. A stale generation cannot publish.

Study dialogs use explicit scoped HTTP operations. Quiz (1–15) and practice (1–20) fetch notes once, validate every item and cited tag, then check the answer key or answer against the same passages. A partial or unverifiable set fails as a whole. Large requests may need fewer items. Schedules are read-only drafts for 1–30 contiguous days and 1–12 hours per day. They use a bounded sample of ready material and up to 100 valid course and owner attempts over 90 days. Scores are self-reported. Fewer than two attempts cannot drive a ranking. The ranking combines recent weakness, observed exam questions and notes at 50/30/20, redistributing missing signals. Counts cover distinct literal question spans in the sample. They are neither a syllabus denominator nor a forecast.

## Recovery and privacy

SQL messages and the run ledger own visible history. Only v2 complex graph turns can allocate an encrypted thread. A custom saver writes one replaceable snapshot at LangGraph node boundaries, with operation digests, next edge, usage, source references and content hashes. No arbitrary Python deserialization is used. A protected pending request and any needed draft are encrypted using a separate key derived from SECRET_KEY. Rotate it only after draining, or invalidate pending threads. Do not log payloads or URLs.

- Persist usage before searches and provider calls. Resume from the last recorded transition, rebuilding excerpts from authorized SQL rows. A completed node is skipped. A crash between a provider response and durable receipt can cause another billed provider attempt within the original budget. Only SQL publication is exactly once.
- Worker generations fence abandoned workers. A clean disconnect records remaining active time. A dead process forfeits its outstanding lease. Explicit resume rechecks the bearer, session version, owner, course fingerprint, expected latest message, time and unique slot. Expired or corrupt state fails closed. A fresh bearer cannot revive a revoked session.
- Resume is available for at most 15 minutes after interruption, with an absolute bound of admission plus 75 seconds and 15 minutes. Publication, failure and cancellation delete the checkpoint immediately. The 30-second maintenance sweep retries expired rows. Deleting a document invalidates course checkpoints. Conversation, KB and user deletion use the same database transaction and cascading keys. There is no second store requiring a separate purge outbox. A failed delete rolls back. Retry the original deletion after fixing the database.
- Each encrypted envelope is limited to 64 KiB. Serialized admissions allow at most 680 slots (44,564,480 payload bytes) and bypass admission at 45 MB reported relation size. This bounds live payloads. Monitor physical PostgreSQL bloat, WAL, old row versions and index space separately. Disable new allocation if approaching the database budget.

## Stream contract

POST /chat/{kb_id} still defaults to v1. Set `stream_version: 2` and a stable random request_id for v2. Responses use SSE, no transformation or proxy buffering, one JSON data line per event and a comment after 15 seconds of silence. The writer adds v, request_id, run_id and seq. Each resumed connection starts a fresh sequence range with run_started. Other events include status, paired tool_started/tool_completed, evidence_ready, provisional token, verifying and revision. A connected run ends with done, error or cancelled. Done follows commit and contains canonical content, IDs, citations, links and verification.

Use authenticated GET /chat/runs/{run_id} or GET /chat/requests/{request_id} when the stream breaks. Read completed history via GET /chat/conversations/{conversation_id}. Use POST /chat/runs/{run_id}/cancel to stop and POST /chat/runs/{run_id}/resume only after an explicit choice. If commit won, load the canonical result. On 409 refresh history. Never blindly resubmit after losing a connection. An incomplete or provisional draft has no copy or trust controls. A selected conversation supersedes older callbacks.

## Reproduction

Use the loopback-only test URL and cached tokenizer and model setup linked above. The paired runner requires full ML dependencies. Generated run files are ignored. No command below requires Groq or Azure.

```sh
# backend
python -m pytest -q -m fast
python -m pytest -q -m postgres
python -m pytest -q -m retrieval
python -m pytest -q -m "agent or contracts or resume or stream"
python -m pytest -q
python -m app.eval.windows
python -m app.eval.run_eval --suite historical --offline
python -m app.eval.run_eval --suite hybrid --offline
python -m app.eval.parity --offline
python -m app.eval.run_eval --suite paired --offline

# frontend
npm ci
npx playwright install chromium
npm run lint
npx tsc --noEmit
npm test
npm run test:e2e
npm run build
```

Playwright uses local ports 3178 and 8178 and a synthetic API. The backend tests separately exercise actual SQL locking, authorization, saver restart and streaming. Browser tests do not establish end-to-end latency through an ingress or a live provider.

## Paired method

[Versioned fixtures](../backend/app/eval/cases_v1.py) contain 18 development cases and 180 held-out synthetic cases across ten disjoint name sets. There are 48 distractors per course. Twelve categories follow the architecture counts. The same templates recur across courses, so nominal support overstates linguistic diversity. The 95 complex cases include comparisons, compound tasks, dependent hops, partial evidence, conflict and plan workflows. Personalized cases exercise the deterministic scheduler separately. Quiz and practice have independent contract and browser checks.

A uses dense-only retrieval and B uses hybrid retrieval with the existing simple controller. C uses a deterministic split with static queries. M is a direct multi-search control with dependent terms. D runs the same dependency logic through LangGraph on complex turns. The seed is 438. Each case shuffles arm order. Identical search inputs share predictions. The index uses real cached BGE, MiniLM and disposable pgvector. An extractive mock returns source lines and tags. A mock verifier accepts the draft. A separate scorer checks required spans, text-to-tag matches, action and forbidden output. Tool sets are scored separately. All failures stay in the denominator. Intervals resample whole courses 10,000 times. Timing here includes cache hits and excludes live inference. Do not interpret it as production latency.

No human adjudication, independent semantic judge, true OCR scan stratum, bilingual holdout, production cold start or quota-approved live sample was collected. Keep the existing published benchmark unchanged.

## Local evidence on 17 December 2026

### Baseline and parity

Every rank matched [the existing frozen artifact](../frontend/app/benchmark/results-v1.json). Unreranked hit@3 and MRR@3 were .872/.734 at 120 words and .919/.731 at 220. Reranked results were .988/.959 and .977/.917. The unchanged 220-word, 40-overlap SQL control had 86/86 candidate hits, 84/86 hit@3, .917 MRR@3 and 86/86 hit@5. Warm SQL retrieval p50/p95 was 1.06/1.16 seconds, with no empty lists or failures. Cases 12 and 46 were the only top-three misses.

The seeded 86-pair replay matched v1 output and usage with zero planning calls. All 172 turns used one draft, one check and two searches. First content excludes status events. The first pair after indexing took 1.27/1.41 seconds direct and 1.20/1.33 seconds graphed for first content/completion. This is server timing with local cached retrieval and mocked provider output.

| Warm p95, 85 pairs | Direct first / done | Graph first / done |
| --- | ---: | ---: |
| Prior Phase 3 handoff | 1.65 / 1.79 s | 1.67 / 1.83 s |
| Phase 3 baseline this session | 1.32 / 1.47 s | 1.33 / 1.48 s |
| Phase 4 replay | 1.28 / 1.44 s | 1.29 / 1.47 s |

These diagnostics do not establish deployment latency or a speed improvement. Machine load varied.

### Initial paired results

[Initial scored run](paired-v1-initial.json) at 02b7483. The first attempt before that commit used a broken citation scorer that treated page numbers as zero-based. Discard that attempt. Regression cases require the correct page and fail missing or swapped tags.

| Arm | Complex complete | Correct tool sets | Terminal done |
| --- | ---: | ---: | ---: |
| A dense | 56/95 | 89/180 | 180/180 |
| B hybrid | 56/95 | 89/180 | 180/180 |
| C deterministic split | 82/95 | 179/180 | 180/180 |
| M direct multi-search | 86/95 | 179/180 | 180/180 |
| D selective graph | 86/95 | 179/180 | 180/180 |

D gained **4.21 percentage points** over C, with a paired course-bootstrap 95% interval of **1.09 to 7.22 points**. It tied M, with zero difference in every course. The predeclared ten-point gate failed. No benefit specific to LangGraph was demonstrated. The nine complex misses concerned comparison plus exam coverage. A separate fact question in course seven ended in a false refusal. No evidence of unauthorized dispatch appeared in the isolated trials or defensive tests.

D retrieved at least one required page in the top three on 139/140 positive retrieval cases. Candidate coverage was 240/240 necessary spans and required cited span coverage was 229/240. All 266 extracted claim/tag pairs matched the cited text. It refused all 15 unanswerable requests and incorrectly refused one of 140 retrieval positives. These exact-text checks are not human precision, recall or faithfulness estimates.

Mean metered complex usage was 512.0 tokens for C and 506.5 for D, a ratio of 0.99. Both averaged 1.47 mock calls, including zero-call plans and conflict handling. Maximum across D was 909 tokens and three calls. Complex p50/p95 completion was 0.20/0.57 s C, 0.18/0.66 s M and 0.21/0.76 s D with shared retrieval predictions. Provider usage is estimated from local prompt and response tokenization.

Use `python -m app.eval.paired_report INPUT.json OUTPUT.json` in backend to validate coverage of the held-out matrix and reproduce a sanitized summary. It refuses to overwrite a file. No benchmark was promoted to the public page.

### Follow-up after the coverage correction

The initial failures showed that retrieving one paper passage could satisfy a two-topic paper task. Commit e4e4ae6 checks each requested topic, keeps usable evidence on retry and requires a citation for each supported exam facet. The [follow-up run](paired-v1-followup.json) used the same questions, labels and scorer. Treat this as a regression replay because the previous errors informed the change. Use fresh courses for an independent release decision.

| Arm | Complete complex tasks | Complex p50 / p95 completion | Mean mock calls | Mean estimated tokens |
| --- | ---: | ---: | ---: | ---: |
| C | 87/95 | 0.25 / 0.73 s | 1.47 | 515.1 |
| M | 91/95 | 0.22 / 0.79 s | 1.47 | 509.7 |
| D | 91/95 | 0.25 / 0.95 s | 1.47 | 509.7 |

The D–C difference remained 4.21 points (95% interval 1.09–7.22). D–M remained zero. Each of C, M and D completed 180/180 trials with 179/180 matching tool sets. D missed four compound requests and one single fact, returning four partial answers and one false refusal. It refused 15/15 negatives, found 240/240 required spans in the candidate pools and cited 235/240. All 272 cited extract pairs matched. D averaged 0.99 times C's tokens, with at most three calls and 909 estimated tokens. No operational gain unique to the graph is established. The extra search for a discovered term is also available in M.

### Local verification and outstanding gates

- The final backend run passed 110 tests in 68.24 seconds with no skips. Overlapping markers passed 87 fast, 23 PostgreSQL, 11 retrieval and 54 agent/contract/resume/stream cases. All 71 cached tokenizer windows passed. No duplicate or stale publication appeared in 100 forced two-writer interleavings. Seven simulated boundary losses reopened the saver connections and resumed without duplicate publication. Tests also cover uncertain charges, session revocation, cancellation, corruption, expiry and stale checkpoints. These simulate worker loss at boundaries without killing a production process.
- Ten Windows fast-suite launches after the evaluations took 13.40–17.15 seconds including process launch, linear p95 16.96 seconds. Other tests and builds running concurrently pushed some earlier launches above 20 seconds. A Linux run in a cached image with Windows bind mounts took 26.56 seconds. Hosted timing remains unconfirmed.
- Frontend ESLint, TypeScript, nine tests, two Chromium workflows and the production build passed. Desktop and 375-pixel dark mobile checks exercised login, synthetic upload, provisional rendering, Stop, interruption, explicit resume, source drawer, regeneration, quiz submission, practice and the study plan.
- Compose validation and both repository Dockerfiles succeeded locally with normal package downloads. The slow CPU wheel took most of the backend build's 29 min 38 s. This leaves little room in a shared 30-minute images job. A rebuild with the final source succeeded. Offline checks passed for pip dependencies, importing the API and saver, reading the tokenizer cache, migrating empty SQLite and loading the Next runtime.
- Hosted Actions returned HTTP 404 through the connector and the CLI was signed out. Verify CI before any merge. No Azure activity, paid inference, real OAuth, production database change, deployment or Phase 5 work occurred. The quality gate is unmet. Keep the graph experimental and collect independently reviewed data before promotion.
