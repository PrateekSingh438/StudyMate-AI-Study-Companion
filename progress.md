# StudyMate progress and chat handoff

**19 December 2026 | Phase 5 East Asia staging deployed | Synthetic PDF upload and worker passed | Free OpenRouter chat and cited answer passed**

Resume [feat/phase-5-azure-staging](https://github.com/PrateekSingh438/StudyMate-AI-Study-Companion/tree/feat/phase-5-azure-staging). Current staging API image source `74c27820af359102383e1dfa40207e3e8ed43e1e` verified on origin. Worker and repair retain the earlier compatible image from `07bf0a1`. See the [Phase 5 runbook](docs/phase-5.md) and [dated handoff](#phase-5-record). See the [Azure deployment](#phase-5-east-asia-deployment) for active resources and delayed billing. No merge, production change or Phase 6. Synthetic free-tier inference verified.

**17 December 2026 | Phase 5 initial checkpoint | Staging pending**

Verified Phase 4 local HEAD and remote branch at 528dd7e6acabccdb72314cfbf23b782c9fe808b7 including e4e4ae6 and the report. Actions returned 404. All 110 baseline tests passed on disposable pgvector. The first three storage tests failed before implementation.

**Updated 17 December 2026 | Phase 4 local implementation | Experimental, rollout held**

Base 13138d6 confirmed locally and remotely. 85 baseline tests and 86 seeded pairs passed. Both GitHub connector lookups returned 404. Local pgvector only. The initial v2 and dependent-query tests failed before implementation.

**Previous update 16 December 2026 Â· Phase 3 implemented and locally verified Â· Hosted CI unconfirmed**

## Start here

Hosted run 35 passed at `9465195`. See the [runtime role checkpoint](#phase-5-runtime-roles) for subsequent changes.

Check `git status -sb`, compare HEAD to `git ls-remote origin refs/heads/feat/phase-5-azure-staging` and confirm ancestry of `528dd7e` and `1c550f7`. Preserve untracked .agents. Verify Actions for the pushed tip with repository access and repeat [offline checks](docs/phase-5.md#verification-on-17-and-18-december) where needed. Account preflight is recorded below. East Asia staging is deployed. Leave both course flags false. The staging approval covers this isolated deployment with a USD 12 ceiling. Verify delayed costs and remaining allowance before further tests.

## Earlier Phase 5 checkpoints

First commits b8df758 and 6c5c396 cover verified external storage and durable outbox delivery. Twenty-three focused tests passed locally including receipt rotation, lost ACK and SQL races. The first migration and restore tests failed before implementation, then passed with the readiness, admission and authentication checks (17 passed). Local Git commits only at this checkpoint. The first push required destination confirmation. With that approval, origin matched 6c5c396 and then 058b9e5. GitHub redirects the historic origin to StudyMate-AI-Study-Companion.

The first expanded run passed 127 tests. After adding real worker exits, 22 storage and job cases passed including 100 forced publication interleavings. Frontend lint, TypeScript, nine tests, two Chromium scenarios and both the Next and frontend Docker builds passed. Every historical and hybrid rank matched. Seed 438 matched 86/86 pairs. The first maximum-page scan timed out at 240 s. A bounded 600 s decoder run and container verification are in progress.

**18 December checkpoint.** Remote dfe1db7 and 1c155d1 verified after push. Final 27 storage/job cases and 137 total tests passed, zero skips. A changed-owner repair test first reproduced a stranded job. Repair now quarantines the obsolete work. The 600 s decoder recovered the full scan within 451 s. Linux API built, offline probes passed and separate job containers completed the missed-dispatch and purge rehearsal. Bicep and synthetic staging parameters compiled locally. No Azure deployment.

## Previous Phase 4 starting point

Resume [feat/phase-4-multi-hop](https://github.com/PrateekSingh438/StudyMate-AI-Study-Companion/tree/feat/phase-4-multi-hop) based on 13138d6. Check local and remote tips, working tree and ancestry of e4e4ae6. Leave .agents untracked. See [Phase 4](docs/phase-4.md) for configuration, evidence, limitations and rollback. Keep both graph flags off. No merge, deployment, paid inference or Phase 5 work is authorized.

## Prior Phase 3 starting point

Resume [feat/phase-3-graph-foundation](https://github.com/PrateekSingh438/StudyMate-AI-Study-Companion/tree/feat/phase-3-graph-foundation) at the Phase 3 handoff. Last implementation commit `ade8f28`, based on verified local and remote Phase 2 tip `5630da6`. That handoff changes only this file after `8afe401`. Main was at `2199733`. Keep local agent settings untracked.

1. Check `git status --short --branch`, `git log -8 --oneline`, remote tips and `git merge-base --is-ancestor ade8f28 HEAD`. Preserve local .agents settings.
2. Check the phase pushes in GitHub Actions with an account that can see this repository. Review the [graph controls and rollback](docs/phase-3.md) and [retrieval benchmark](docs/phase-2.md) against architecture sections 8â€“10, 13â€“14 and 20â€“21.
3. Keep the phase branch separate. Do not merge, provision or deploy without authorization. A push to main can deploy the frontend independently.
4. Update the checklist below at every phase handoff. Use focused commits and verify the pushed SHA.

## Phase tracker

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Stabilize the current application | Implemented and locally verified. Release pending |
| 2 | Retrieval reliability and benchmark | Implemented and locally verified. Hosted CI unconfirmed |
| 3 | Controlled graph foundation | Implemented and locally verified. Graph off by default |
| 4 | Multi-hop reasoning, persistence and live experience | Locally implemented, release gates open. Multi-hop off by default |
| 5 | Azure staging and storage | Neon roles verified. Run 39 passed. East Asia API and jobs deployed. Synthetic PDF ingestion and free OpenRouter cited chat passed. Full staging gates pending |
| 6 | Production cutover and validation | Planned after staging and release approval |

## Phase 4 implementation checklist

- [x] Match remote Phase 3 and run baseline, create dedicated branch. Initial graph and stream increment f960e60.
- [x] Exercise encrypted Postgres recovery at seven node boundaries and reject six invalid resumes. All 13 disposable PostgreSQL tests passed with fresh saver connections.
- [x] Integrate sourced dialogs and course analytics in b78758c. Client recovery, status and provisional rendering tested on Chromium desktop and dark mobile, with a fixed local API. Frontend lint, tsc, 9 tests and build passed.
- [x] Evaluate the five arms on development and held-out fixtures. Discard the invalid page-offset scorer. Corrected initial gain 4.21 points, 95% interval 1.09 to 7.22. Experimental only.
- [x] Fix separate exam-topic coverage and preserve evidence after a timeout. Local 110 tests passed together. See the final build and follow-up summary below.

## Phase 4 record

**17 December 2026** Â· Branch `feat/phase-4-multi-hop` from verified Phase 3 `13138d6`. Implementation commits `f960e60`, `8d6f503`, `b78758c`, `94eb285`, `02b7483`, `e4e4ae6` and report generator `feb1a93`. The last runtime change is `e4e4ae6`. No merge, deployment, paid inference, production changes, Azure provisioning or Phase 5 work. Azure spend remains $0 against $100 over 12 months. Local pgvector container stopped.

- **Decisions.** [Phase 4 runbook](docs/phase-4.md) covers additive migration 004_recovery, serial bounded DAG execution, strict study outputs, course-scoped attempts, optional encrypted psycopg3 snapshots at LangGraph boundaries and v2 progress. SQL is canonical. A direct connection to the same database is required for durable recovery. One generation owns publication. Prior edits and v1 request digests remain compatible.
- **Local verification.** Commands and limitations are in the runbook. All 110 backend tests passed, no skips. Fast 87, PostgreSQL 23, retrieval 11, combined agent/contracts/resume/stream 54, markers overlap. Ten Windows fast launches after evaluation had linear p95 16.96 s. Linux cached image under load took 26.56 s. All 71 cached tokenizer windows passed. Zero duplicate or stale publications in 100 interleavings. Frontend lint, TypeScript, nine tests, two Chromium workflows and production build passed. Both repository Docker builds, Compose and offline runtime checks passed.
- **Retrieval and replay.** The local historical and SQL files `backend/historical-v1-13138d61-142001.json` and `backend/hybrid-v1-f960e602-142150.json` matched all frozen ranks, including 86/86 SQL candidate hits, 84/86 hit@3, .917 MRR@3 and the 220/40 control. The 86 seeded v1 pairs matched, with no planner calls. Warm direct/graph first-content p95 was 1.28/1.29 s and completion was 1.44/1.47 s. No published benchmark changed.
- **Complex tasks.** [Initial](docs/paired-v1-initial.json) and [follow-up](docs/paired-v1-followup.json) summaries use 180 synthetic cases across ten courses, real cached retrieval and mocked inference. Initial C/M/D successes were 82/86/86 of 95. The same fixtures after per-topic grading yielded 87/91/91. The 4.21-point gain over C has a course-bootstrap 95% interval of 1.09 to 7.22. No gain over M. The ten-point gate failed. D matched 179/180 tool sets and finished 180/180. No unauthorized dispatch was observed. These checks cannot establish human grounding.
- **Hosted status and rollback.** GitHub Actions lookups returned 404. Both repository names resolved to remote `e4e4ae6` before the handoff. Automatic approval review initially blocked the final report push. Verify local and remote SHAs on resumption. Keep both course flags false. To roll back, disable new multi-hop turns, retain checkpoint readers while draining, then clear CHECKPOINT_URL. The shared image job has a 30-minute timeout and local backend package downloads alone approached that limit.

## Phase 3 implementation checklist

- [x] Confirm Phase 2 remote base, implementation and local baseline. 50 fast tests passed and 71 cached model windows passed. Actions API returned 404.
- [x] Fence chat admission and publication in SQL. The two new contract tests failed before implementation. 13 focused tests passed with the new ledger in `e0b430f`. Later checks cover API integration and concurrent publication.
- [x] Add per-stage and per-turn metering, rolling SQL provider limits and one guarded transient retry. Historical reranking reproduced .988/.959 and .977/.917 offline.
- [x] Bound direct and graph execution and preserve SSE v1. Three API and tool cases failed before wiring dispatch. Seed 438 replay and synthetic cycle, scope, disconnect and revision tests passed. Local fast 69 and PostgreSQL 7 passed including 100 two-writer interleavings. Frontend lint, TypeScript, 7 tests and build passed.
- [x] Compare frozen retrieval results. All historical and SQL file ranks matched Phase 2, including 86/86 SQL candidate hits and 84/86 hit@3.
- [x] Expand parity to the full 86-question SQL corpus. The first replay found that question 78 could exceed the verifier input window. Count both templates when packing, reserve the full answer and recheck access before a provider retry. All 86 pairs matched on rerun. Full local suite passed 83 tests including a lost commit acknowledgement.
- [x] Exercise explicit source filters, stale worker cleanup and SQLite write locking. Reuse a migrated empty template for isolated API tests. Final marker checks passed with the cached GPT vocabulary. Fast 77, PostgreSQL 8, retrieval 11 and agent or contracts 29, with overlap across markers.
- [x] Document [recovery and verification](docs/phase-3.md). Compare the pushed tip with local HEAD at handoff. Keep graph off by default. No Azure, live inference, checkpoints or deployment.

## Phase 3 record

**16 December 2026** Â· Base `5630da6`. Implementation commits `e0b430f`, `a317d31`, `46b2c82`, `195a4d8` and `ade8f28` pushed to `feat/phase-3-graph-foundation`. No merge, deployment, paid inference or cloud provisioning. Azure spend $0 against the $100 annual student budget. No Phase 4 work.

- **Decisions.** SQL conversations and messages remain canonical. Alembic `003_chat_runs` adds the default-off course flag, owner-scoped request digest, paired conversation key, partial unique active slot, lease, terminal state and usage. Matching completed requests replay the saved v1 response. Changed content or a replaced answer returns 409. Disconnect cancels the run. The current session, course, active sources and latest message guard publication. The 30-second sweep handles abandoned leases. Old v1 clients keep their original run correlation.
- **Execution.** LangGraph 1.3.3 and the direct loop call the same guarded nodes and fixed server-scoped tools. All shipped turns use the simple profile. There is no planner call, persistent saver, v2 stream or multi-hop dispatch. A single coordinator meters retries, inputs, outputs and tool operations. SQL holds capacity for verification across users. Tokenizer counts use the local o200k vocabulary with a conservative byte fallback. Rollout and limits are in [Phase 3](docs/phase-3.md).
- **Local checks.** Run the commands in [offline verification](docs/phase-3.md#offline-verification). All 85 backend tests passed together in 32.17 s. With the vocabulary installed, fast 77, PostgreSQL 8, retrieval 11 and agent or contracts 29 passed with zero skips. Markers overlap. Dependency check passed. No stale or duplicate publication in 100 forced PostgreSQL interleavings. Simulated commit acknowledgement loss replayed one result. Concurrency checks include provider holds and session revocation during a retry. All 71 tokenizer window samples passed. Frontend ESLint, TypeScript, 7 tests and production build passed. Compose configuration passed with a synthetic key. The disposable database was stopped.
- **Fast timing.** Ten local Windows runs of 75 tests before template reuse took 17.72â€“21.51 s including launch with linear p95 20.71 s. Ten runs of the final 77 tests took 11.67â€“14.27 s with p95 14.04 s. Each client gets an independent copy of an empty migrated database. Migration and PostgreSQL tests still start separately. Other local work overlapped. Hosted runner performance remains unknown.
- **Retrieval comparison.** The offline historical and hybrid runs reproduced every Phase 2 file rank. Local outputs `backend/historical-v1-5630da6d-225049.json` and `backend/hybrid-v1-e0b430ff-225300.json` compared with [the frozen artifact](frontend/app/benchmark/results-v1.json). Reranked 120 and 220 hit/MRR .988/.959 and .977/.917. SQL 86/86 candidate hits, 84/86 hit@3, .917 MRR@3, 86/86 hit@5, zero failures or empty lists. Warm search median/p95 1.32/1.49 s versus 2.37/2.62 s previously. Separate synthetic stress run measured .86375 forced HNSW overlap and 1.0 served. These are local diagnostics on one small labeled course and synthetic vectors.
- **Paired replay.** `python -m app.eval.parity --offline` used seed 438, real cached retrieval, disposable pgvector, mocked Groq and stubbed quota charging. All 86 direct/graph pairs matched on normalized v1 frames, committed status and counters. Each of 172 turns used one draft, one check, two searches and zero planner calls. Only IDs 12 and 46 missed the top three in both arms. The second full run after the authorization changes measured first content/done at 1.64/1.79 s direct and 1.60/1.76 s graph on the first pair after indexing. Warm p95 over 85 pairs was 1.65/1.79 s direct and 1.67/1.83 s graph. These server timings exclude browser transport and live provider latency. The final source-filter and lease cleanup changes also passed the seeded HTTP replay.
- **Local images.** The repository Docker builds stopped on a PyMuPDF download timeout from files.pythonhosted.org and npm ci ECONNRESET. Both images built locally with alternate cached dependencies under the `phase3-cached` tags. Backend used the Phase 1 base plus local Linux wheels and vocabulary, installed current requirements offline, checked dependencies, imported the app and migrated empty SQLite. Frontend used the Phase 1 node_modules with unchanged dependency lock and rebuilt the current Next app. Isolated Linux containers also passed 77 fast tests and 7 frontend tests with current read-only sources and networking disabled. Recheck normal Docker builds with working package downloads before release.
- **Hosted CI and release.** GitHub Actions API returned 404 and the local GitHub CLI was signed out. No hosted status inferred. Live OAuth, model entitlement, real provider token accounting, human grounding, cold startup and larger courses remain unverified. A blocked native read may outlive cancellation, with its publication fenced.
- **Rollback.** Set `knowledge_bases.graph_enabled` to false for the target course or all courses. New turns use direct execution. Allow running turns to finish or expire within 40 seconds. Retain the SQL schema and v1 replay reader. See [the operator procedure](docs/phase-3.md#rollout-and-recovery) before changing writers.

## Phase 2 implementation checklist

Historical hit and MRR reproduced. SQL recovered 86/86 candidates and 84/86 top-three files. 52 tests passed with evidence reload and filtered PostgreSQL rollback. 50 tests passed after retrieval fixes on SQLite and PostgreSQL. Five new regression tests failed before fixes, including the 260-word case.

**Goal** â€” make retrieval changes measurable and keep every citation traceable to its source page after a chat reload.

- [x] **Freeze the baseline first.** Inspect `backend/app/eval/{run_eval.py,corpus.py,dataset.json}`. Add an explicit offline mode before running the evaluator. The original runner could invoke Groq and overwrite local results. Preserve the historical corpus, labels, model revisions, settings and results.
- [x] **Write failing retrieval tests.** Start with the 40-word overlap plus 220 compound identifiers from audit item 16. Cover token limits including source prefixes, OCR, formulas, Unicode, page boundaries and long sentences. Keep the 220-word chunk and 40-word overlap as the control.
- [x] **Fix retrieval and routing.** Inspect `backend/app/rag/{chunker,store,hybrid,retriever,query_router}.py` and `backend/app/routers/chat.py`. Test duplicate backfill, filtered courses, rare terms, mixed recap and study questions, and standalone follow-ups. Separate duplicate, score-floor and top-k counts.
- [x] **Preserve evidence.** Version the index and message metadata with additive migrations and legacy readers. Keep document, page, source version, citation mapping and exam links through reload. Test deleted sources and wrong-owner access. Preserve existing SSE token and done events. Reuse the Phase 1 revision recheck and neutral verification state.
- [x] **Measure both paths.** Compare the frozen historical suite with the applicationâ€™s hybrid retrieval on disposable PostgreSQL with pgvector and full-text search. Record exact-search reference results, retrieval failures, sample counts, latency and configuration. Have `frontend/app/benchmark/page.tsx` display a versioned result artifact with provenance. Keep the old index available for rollback.

**Acceptance targets from the review** â€” the historical 86-question, 18-document suite with reranking reported hit@3 / MRR@3 of 0.988 / 0.959 at 120 words and 0.977 / 0.917 at 220 words. Reproduce within 0.002 and investigate changed query IDs. These are historical file-level scores. Measure SQL candidate recall separately against the 0.95 target. Report any missing evidence or failed gates.

Run from `backend/` with the disposable URL and cached models described in [Phase 2](docs/phase-2.md).

```sh
python -m pytest -q -m retrieval
python -m app.eval.windows
python -m app.eval.run_eval --suite historical --offline
python -m app.eval.run_eval --suite hybrid --offline
```

## Phase 2 record

**16 December 2026** Â· Base `2ddb1fb`. Implementation commits `10abb65`, `7cee2a7`, `36145e7`, `2d14d21`, `a791330` and `8afe401` pushed to feat/phase-2-retrieval. No merge, deployment, cloud provisioning, paid inference or Azure spend. The disposable local database was stopped.

- **Retrieval** uses 220 words, up to 40 overlap, both pinned tokenizers, a bounded title and 96 query tokens for reranking. Mixed recap questions retrieve. Short standalone topics avoid rewriting. Unicode lexical matching and duplicate, floor and limit counts are separate. Small filtered scopes use exact search. Short approximate lists retry exactly.
- **Evidence** uses Alembic `002_evidence`, document source IDs, active index versions and versioned message evidence. Legacy snippets survive. The drawer aborts obsolete requests. Reload checks source ownership, page and version. Verification keeps one independently rechecked revision or neutral status. Token and done events remain compatible.
- **Local checks** passed with zero skips. Fast 50 in 17.65 s after reducing bcrypt rounds only for synthetic accounts (previously 29.38 s). PostgreSQL 6. Retrieval 11 overlapping those suites. Both cached models passed 71 final chunks. Frontend lint, TypeScript, 7 tests and Next production build passed. Model-backed retrieval was real. Chat providers were mocked. Docker images and live OAuth/Groq were not revalidated. No ten-run timing series was collected.
- **Measured results** in [results-v1.json](frontend/app/benchmark/results-v1.json) reproduce all four historical rows within .002. Reranked 120 and 220 hit/MRR were .988/.959 and .977/.917. Hybrid SQL on the single bundled course achieved 86/86 candidate hits, 84/86 hit@3, .917 MRR@3 and 86/86 hit@5. No failures or empty lists. Warm median/p95 2.37/2.62 seconds. No top-three rank changes against the reproduced 220 run. The control replays Phase 1 selection on the exhaustive shared pool. Prior aggregate results lack query-level IDs. Forced HNSW overlap was .86625 on a separate synthetic stress run, versus 1.0 served. Larger labeled courses, page-level adjudication and live answer quality remain unmeasured.
- **Hosted CI** unknown. GitHub connector and public Actions API returned 404 and the local GitHub CLI was signed out. Check all jobs before merge. Local success cannot establish hosted status.
- **Rollback** switch only documents with retained version 1 chunks back to that pointer and matching count under Phase 2. Restore a matching backup for the older app. See [compatibility notes](docs/phase-2.md#compatibility-and-rollback). The original local results file was preserved.

## Next chat

Run 35 passed both backend integration steps and the required check. Use the signed-in Actions page if the connector returns 404.

Resume `feat/phase-5-azure-staging`. Check the remote SHA and GitHub Actions first. Follow [staging gates](docs/phase-5.md#staging-gates) and architecture sections 15 to 21. Review the account preflight below. Review the [Azure deployment](#phase-5-east-asia-deployment). Confirm DNS, delayed costs and replica counts before a synthetic test. Verify remaining grants or use the conservative estimate without grants. Require explicit approval for any provisioning, expense or live inference. Keep synthetic data separate. No production migration, merge, legacy byte retirement or Phase 6.

## Prior Phase 4 next brief

Review the Phase 4 implementation and confirm hosted Actions using repository access. Reassess the experimental controller with independent, adjudicated coursework before any rollout. Preserve the direct, deterministic multi-search and graph arms and the 10-point paired gate. Do not promote synthetic results as human-reviewed quality. Check session revocation, source invalidation and recovery on any future writer change. Phase 5 requires separate authorization.

## Prior Phase 3 next brief

Resume `feat/phase-3-graph-foundation` and check the hosted jobs for the pushed tip, especially both Docker builds. Rerun the seeded replay before changing routing. Phase 3 is a local foundation for Phase 4 planning. Wait for explicit authorization to start. Keep the default-off flag, v1 clients, zero planner calls on simple turns, 220/40 control, â‰¥.95 candidate recall and .002 historical tolerance. Read Â§20 Phase 4 and Â§21 before designing the comparison plus exam holdout. Measure complex-task success separately from graph termination.

## Phase 1 record

**16 December 2026** â€” Ten implementation commits from `445a25b` through `e43bace`. The initial seven regression cases failed as expected. All passed after the fixes.

| Area | Current state |
| --- | --- |
| Models | Groq still serves GPT-OSS 20B by default and 120B as an option. BGE embeddings and MiniLM reranking load lazily. |
| Access | Browser-bound Google sign-in, one-use exchange, SQL quotas, owner checks, session revocation and short-lived in-memory tokens. Refresh requires signing in again. |
| Data | SQLAlchemy, PostgreSQL with pgvector, local SQLite and Alembic revision `001_stabilize`. Source bytes stay in SQL. Leases guard indexing and publication. No storage migration occurred. |
| Answers | Strict verifier output, one checked revision, neutral unavailable state and protection against incomplete or stale regeneration. |
| Checks | 41 fast backend tests, 4 disposable PostgreSQL tests and 4 frontend tests passed locally. Lint, TypeScript, Next.js production build, Compose validation and both clean Docker builds passed. |

**Still open** â€” Hosted CI status was unavailable. Live Google OAuth and Groq account support remain unverified. Existing Google users need verified identity linking before rollout. Review [release and rollback steps](docs/phase-1.md) before touching a live database. A push to `main` can deploy the frontend independently of the API.

## Checks and constraints for every phase

- From `backend/` run `python -m pytest -q -m fast` and `python -m pytest -q -m postgres`. Follow [the disposable database setup](docs/phase-1.md#reproduce-locally). Count skips separately. Use the full ML dependencies for real local retrieval measurements.
- From `frontend/` run `npm run lint`, `npx tsc --noEmit`, `npm test` and `npm run build`. Follow local frontend instructions before editing Next.js code. See [CI](.github/workflows/ci.yml) for dependency installation and image builds.
- The user has **$100 in Azure for Students credits over 12 months**. Phases 1â€“3 used $0 in Azure credits. Keep inference tests offline. Azure Blob is an opt-in staging adapter. PostgreSQL remains the default. Keep paid inference, cloud provisioning, live migration and production deployment outside the current local scope.
- Keep credentials, personal documents, local agent settings and user data out of commits. Use synthetic test data. Record mocked and live checks separately.

## Update this file at every phase handoff

Update the header, branch guidance, tracker and next brief. Keep prior phase records. Append a dated entry using the fields below, including at a partial handoff. Commit the update on the working branch and verify the push. Use the last implementation SHA so the documentation commit never needs to reference itself.

| Field | What to record |
| --- | --- |
| Phase, date and status | Scope completed, pending or blocked |
| Branch and implementation commits | Base, last implementation SHA, merge and deployment state |
| Decisions and changes | Important files, interfaces, schema, models, costs and compatibility |
| Verification | Commands, pass/fail/skip counts, metrics before and after, artifact paths |
| Open items and rollback | Unverified checks, blockers, release risks and recovery steps |
| Next chat | First concrete action, branch to resume and acceptance criteria |

## Phase 5 record

**18 December 2026** | Local implementation and verification complete. Azure staging and release acceptance remain open. Based on the verified Phase 4 tip `528dd7e6acabccdb72314cfbf23b782c9fe808b7` including `e4e4ae6`. This supersedes the earlier uncertain Phase 4 push status. Branch `feat/phase-5-azure-staging`. Pushed implementation commits `b8df758`, `6c5c396`, `058b9e5`, `dfe1db7`, `1c155d1`, `f1f5d05`, `1c550f7`. GitHub redirects the configured Rag-pdf origin to StudyMate-AI-Study-Companion. No merge, deployment, real data, Azure resources or provider spending.

- [x] **Storage and recovery.** First storage and migration cases failed before implementation. Added immutable SQL/local/Blob originals, revisions 005_storage and 006_outbox, queue and inline execution, leased publication, cleanup, manifest and receipt replay. SQL retains original bytes. Copy interruption and resume verified 2,338 bytes with one missing exception. Twelve-row inventory reported four snippet-only exceptions. Synthetic encrypted restore and double replay passed for document, course and account deletion.
- [x] **Verification.** [Commands and evidence](docs/phase-5.md#verification-on-17-and-18-december) include backend 137 passed from 110 baseline, no skips, fast 87, PostgreSQL 29, storage or jobs 27 and retrieval 11 with overlapping markers. After build ten Windows launches reached p95 19.49 s versus 26.16 s under build load. Zero stale or duplicate publications across 100 forced ingestion and 100 chat races. Worker exits on both sides of commit, lost receipt and changed-owner quarantine passed. Frontend lint, TypeScript, nine unit tests, build and two Chromium scenarios passed.
- [x] **Retrieval.** Local `backend/historical-v1-b8df758b-203254.json` and `backend/hybrid-v1-6c5c3967-203622.json` matched all ranks. Candidate hits 86/86, 84/86 top three, MRR .917. All 71 tokenizer windows and 86 mocked parity pairs passed. No change to the published benchmark or the prior failed ten-point multi-hop gate.
- [x] **Containers.** Both Docker builds, Compose, Bicep and dummy parameters passed. Offline Linux API 922 MB content versus 760 MB previously. Final probe smoke 12.35 s. Real local queue recovery and deletion with separate containers passed. Warm 100 successful turns per 1/2/4/8 clients, first-token p95 .226/.519/1.123/1.620 s with 32 retries at eight. Cached image 30-minute soak completed 472 turns with no errors, 33.5% peak including bursts. Maximum-page scan succeeded after raising the decoder limit, 34.5% peak and no observed OOM. See [load caveats](docs/phase-5.md#linux-resource-measurements).
- [ ] **Hosted gates.** Both Actions lookups returned 404 for the implementation SHA. Hosted jobs and actual Azure scale, permissions, identity, Neon latency, managed restore and billing controls are unverified. Disposable emulator and pgvector services stopped. No spend. Estimated synthetic window $1.93 against $12. Conservative regular ceiling $4.92/month and $79.02/year including $20 releases. Refresh operator meters and verify the subscription before any authorized run.
- [ ] **Rollback and next chat.** Keep `graph_enabled` and `multi_hop` false. Use the compatible reader, `READ_PREFERENCE=legacy` and `STORAGE_BACKEND=postgres` with retained Blob access. Drain workers and replay fresh receipts on isolated restore. Keep legacy bytes for at least 14 days after any approved cutover and require separate disposal approval. Confirm the Phase 5 remote and hosted checks first. Follow the [approval and recovery runbook](docs/phase-5.md). Phase 6 is on hold.

## Phase 5 Azure preflight checkpoint

**18 December 2026** | Read-only Azure CLI checks completed after the user signed in. The implementation SHA remains `1c550f7` on `feat/phase-5-azure-staging`. The student offer, active spending protection, USD credit term and Owner access have been verified. The reported full $100 balance and $0 usage are consistent with the empty resource inventory. Required providers were registered by the user and verified by CLI. No resource groups, resources or budgets exist. No deployment or inference ran.

- [x] Azure policy allows East Asia and excludes the original Central India candidate. Resource provider metadata confirms East Asia supports managed environments, container apps, jobs and storage accounts. The subscription quota allows one environment with zero used. Environment-level Consumption cores and actual deployment/identity permissions still require staging validation.
- [x] Public [retail prices](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices) give $0.216 per active hour at 2 vCPU / 4 GiB in East Asia, $0.024 per GB-month of Hot LRS and $0.12 per GB of paid egress in the first paid tier. Using the existing conservative volume assumptions, eight equivalent staging hours cost about $1.93, twenty regular hours cost $4.93/month, and twelve regular months plus $20 experiments cost $79.15. Grant availability remains unverified. Reprice before deployment. Update the storage-cost coefficients and the region parameter before any authorized provisioning.
- [ ] Hosted Actions lookup for `d95da7a` returned 404 again. Confirm the branch run with repository access. Prepare a separate synthetic Neon database, reviewed private image digest, restricted preview ingress and all protected staging parameters. Obtain separate deployment authorization and verify a stop procedure, budget alerts and live environment quota before testing. Phase 6 stays on hold.

## Phase 5 CI checkpoint

**Update** | [Run 35](https://github.com/PrateekSingh438/StudyMate-AI-Study-Companion/actions/runs/50302313422) passed all six jobs at `9465195` including the required check. Azurite started in 16 seconds and the storage and PostgreSQL steps both passed.

**18 December 2026** | Branch `feat/phase-5-azure-staging` after `0b4e151`. [Run 33](https://github.com/PrateekSingh438/StudyMate-AI-Study-Companion/actions/runs/50294583842) passed frontend, both image jobs and templates. Backend fast tests passed, then the emulator probe exited with curl code 56 before storage and PostgreSQL tests. A loopback reset reproduced exit 56 with the old flags. Bounded retries with `--retry-all-errors` recovered with exit 0. CI now probes both ports and prints emulator diagnostics on failure. Workflow YAML parsed locally. Verify the new hosted run before staging. No merge, deployment or Azure spending.

## Phase 5 Neon checkpoint

**18 December 2026** | On `feat/phase-5-azure-staging` at implementation and CI tip `9465195`, initialized the approved isolated Singapore staging schema over a direct TLS connection with certificate and hostname verification. PostgreSQL 18.7 started with an empty public schema. Alembic applied all six revisions under the migration lock in one transaction through `006_outbox`, including pgvector 0.8.7.

- Verified before commit and after reconnecting. All 18 expected tables including Alembic metadata, 44 indexes, all mapped columns, valid HNSW and GIN indexes, and a 384-dimensional cosine comparison passed. Zero application rows. A second upgrade to head preserved the revision row.
- Only the staging database schema was initialized. Runtime roles, pooled access, application load testing, private image publication and Azure deployment remain pending. Keep the owner connection restricted to migrations. Preserve the additive schema on rollback. No merge, production changes, live inference or Azure expenditure.

## Phase 5 runtime roles

**18 December 2026** | On `feat/phase-5-azure-staging` after `a5f0865`, created separate API, worker and repair logins in the isolated Neon staging project. All three passed direct and pooled TLS login and targeted SQL checks. No schema creation or migration table writes. Worker and repair reads of password hashes were denied. Job queries now use storage identifiers without loading user profiles. PostgreSQL row locks require limited update rights, including worker access to the creation timestamps on users and knowledge bases. Keep the owner separate and rotate its exposed credential before further use.

Generated passwords are encrypted with Windows DPAPI in the ignored local backend virtual environment. Preserve them before replacing that environment. Local pytest passed 107 with 31 skipped, including a passing regression for adoption, claim and original retrieval. Hosted run 35 predates these edits. Verify new CI and exercise synthetic end-to-end application traffic before rollout. No image publication, Azure deployment, Azure spend, production change or merge.

## Phase 5 private image

**18 December 2026** | [Hosted run 37](https://github.com/PrateekSingh438/StudyMate-AI-Study-Companion/actions/runs/50347410733) passed for the pushed role changes at `6120cff3ef99ba573c613845596b5d4a9626e8f8`. The full SHA is the image tag and OCI revision. This subsequent handoff changes documentation only.

```text
ghcr.io/prateeksingh438/studymate-api-staging-7b2f9c@sha256:82b5a6561954a0312f3de9f1127b72105d6e17048639191b93b65718939cd1be
```

- Locally built Linux amd64, 921,509,788 bytes reported by Docker. Verified API and job imports, embedding and reranking models, OCR and tokenizer offline as UID 10001 with read-only root and temporary scratch. Checked the application tree for encrypted files, virtual environment and dotenv files. Published identical runtime layers without a repository source label to avoid automatic collaborator access.
- GitHub Packages showed Private. Anonymous manifest access returned HTTP 401. Authenticated remote manifest inspection matched the local index digest. Use the pinned reference for API, worker and repair. Keep the publishing token out of Azure. A separate read-only pull and Azure cold start remain untested.
- No Azure deployment, spend, production change, merge or live inference. Complete the regional pricing, resource plan and credential checks before requesting Azure approval.

## Phase 5 East Asia preparation

**18 December 2026** | On `feat/phase-5-azure-staging` after verified remote `1ef52ad`. The encrypted Windows registry credential is ignored by Git. GitHub confirmed only `read:packages`. Independent registry requests verified the index, Linux amd64 manifest, configuration digest and revision of the first private image and read a sample from all 14 layers. This did not use Docker's publisher credentials or perform a full Azure cold pull.

Updated the Bicep defaults, runtime cost estimate and runbook from the East Asia retail API. Without grants the supervised 8-equivalent-hour scenario is $1.93, the 20-hour month $4.93 and the annual plan including $20 experiments $79.15. Forecasts do not cap charges. Local Bicep template and synthetic parameters compiled in memory. All three isolated control tests and diff checks passed.

The published digest above predates the East Asia cost changes. Verify hosted CI, publish a fresh private image with approval and pin its verified digest. Confirm the HTTPS test frontend, tester CIDR, alert recipient, UTC stop time and owner credential rotation before requesting deployment. No Azure provisioning, expenditure, merge, production change, live inference or Phase 6.

## Phase 5 East Asia image

**18 December 2026** | [Run 39](https://github.com/PrateekSingh438/StudyMate-AI-Study-Companion/actions/runs/50351654884) passed for verified branch revision `07bf0a19368470d8690df4a2a49dfdaf6d157805`. The local Linux amd64 build passed offline API and job imports and the East Asia cost check. This handoff changes documentation only.

Use this immutable reference for the API, worker and repair in the proposed staging deployment. It supersedes the earlier image from `6120cff`.

```text
ghcr.io/prateeksingh438/studymate-api-staging-7b2f9c@sha256:11d8903a1e8757ad43e65696c63432017917933dad8162419ea1e1d2be0f9f3b
```

The local and published digests matched. GitHub reported private visibility and anonymous manifest access returned HTTP 401. The separate read-only token verified the full commit tag, index, Linux manifest, configuration and revision and sampled all 14 layers. A full cold pull from Azure remains untested.

Next confirm the test frontend origin, tester CIDR, alert recipient, stop time and exposed owner credential rotation. Review the resource plan and obtain separate deployment approval. No merge, Azure resources, spend, production changes, live inference or Phase 6.

## Phase 5 East Asia deployment

**19 December 2026 IST** | On `feat/phase-5-azure-staging` after verified remote `fe0e0bc`. The user authorized isolated Azure staging up to USD 12, confirmed rotating the exposed Neon owner password and approved single-IP ingress, local browser origin and account email alerts. The old encrypted owner file predates rotation. Do not reuse it. Only the separate runtime logins were sent via secure parameters. The owner and live provider credentials stayed outside Azure.

- Azure for Students, East Asia, `rg-studymate-stage-ea`. ARM validation passed after omitting the unsupported log destination. Initial what-if reported 20 creates, seven unsupported role assignments and no deletions or changes. Read back four identities, three container grants and four queue grants. Storage rejects shared keys and anonymous Blob access. Confirm data-plane permissions in synthetic tests.
- The initial environment was Express and both jobs failed. The API alone deployed. After validation and preview, the in-place update using API `2026-07-01` with explicit WorkloadProfiles succeeded. Azure restored the API, and the jobs-only retry succeeded. Only Consumption is enabled. The quota reported 100 Consumption cores. No paid log destination. Historical failed deployments remain visible.
- Verified the [pinned image](#phase-5-east-asia-image) on `sm-stage-api` (0?1 replicas), `sm-stage-worker` (event, maximum one execution) and `sm-stage-repair` (every six hours UTC). Read back the HTTPS restriction and one approved IPv4. The local resolver retained the earlier address and failed TLS. Google and Cloudflare resolved the updated Azure IP. Connecting to that IP with the original hostname and certificate validation returned HTTP 200 on `/health`, `/startup` and `/ready`, including the Neon revision check and CORS for `http://localhost:3000`. Never bypass TLS checks.
- Ended supervised requests after the probes. At 18:39 UTC on 18 December Azure confirmed the active API revision was `ScaledToZero` with zero replicas. Neither job had executed during the initial checks. The queue scaler and six-hour repair schedule remain enabled.
- The budget feed uses INR. Replaced the initial 5 billing units with INR 400 and verified six enabled actual and forecast rules. Alert delivery is untested. The budget is advisory. Reconcile delayed charges, retained storage, polling and periodic repair costs against the USD 12 ceiling. The local template compiled and diff checks passed. Run 39 covered the image source, not these infrastructure changes.
- No production change, live inference, merge or Phase 6. Still pending normal local DNS verification, synthetic upload and job execution, recovery, performance, billing reconciliation and Vercel preview integration.

## Phase 5 Azure synthetic upload checkpoint

**19 December 2026 IST** | Used the approved East Asia staging API from the allowed tester network with TLS hostname verification against the current Azure IP. Registered a randomly generated synthetic account, created one knowledge base, uploaded the 2,338-byte local PDF fixture and polled document status. The file reached `ready` with two indexed chunks. Authenticated download matched the fixture byte for byte. Azure reported one worker execution `Succeeded`, started 18 December 2026 18:50:03 UTC and ended 18:51:21 UTC. No external AI provider was called.

The synthetic account, knowledge base, document and stored object remain in staging for follow-up verification. The local system resolver still returned the earlier environment address, so the test used the current public DNS address with the original hostname and full certificate validation. Next run scoped retrieval, cleanup, recovery and billing checks. Production Vercel still targets the earlier backend.

## Phase 5 Groq staging configuration

**19 December 2026 IST** | User supplied the separate Groq secret in Azure Portal. Model-listing verification of the local encrypted key returned HTTP 200 and both GPT-OSS 20B and 120B were listed. Configured the staging API with GROQ_API_KEY referencing groq-api-key and GROQ_MODEL set to openai/gpt-oss-20b. Revision sm-stage-api--0000001 became Healthy and all three HTTPS probes returned 200. The user confirmed local browser registration and the tester rule matches the current public IPv4. Live generation remains untested. The manual Groq settings must be preserved in subsequent API deployments.

## Phase 5 free OpenRouter integration

**19 December 2026 IST** | Groq generated HTTP 200 locally, but Azure East Asia returned HTTP 403 even for model listing. The manually configured Groq secret matched the locally verified key. OpenRouter catalog access returned HTTP 200 from Azure and the encrypted OpenRouter key was verified as free tier. The Gemma free variants returned provider-side 429. Flint v1.1 free produced valid structured JSON locally. Added a provider selection, a free-model allowlist, zero-price routing, scoped key reference, shared request accounting and daily cap of 40 requests in the staging deployment configuration. Existing Groq mode remains the default outside staging. All local tests passed (108 passed, 31 skipped); Bicep compiled with dummy inputs. Azure secret configured and revision 0000002 has the new reference but the previous image. Remote console handshake returned 404, so the authenticated Azure generation and image rollout remain pending. No production rollout or merge.

**OpenRouter deployment update** | Hosted run 43 passed for aaa0283. Published and verified private digest sha256:0b2fdf569aadfc286bccb88e45b75a29c65517616d9e84d90e3784c776dd2fd8 by completing the OCI manifests after Docker push connection closures. Read-only pull sampled 14 layers. Revision sm-stage-api--0000003 serves the OpenRouter catalog and passes database readiness. A synthetic greeting returned interrupted and logs classified TimeoutError. A short local free Flint greeting finished in about five seconds, close to the six-second talk allowance. Provider-specific stage durations now allow slower free routing within the existing overall deadline, token limits, and three-second finalization reserve. Thirty targeted tests passed. Azure retest and refreshed image pending.

**Final OpenRouter staging verification** | [Hosted run 44](https://github.com/PrateekSingh438/StudyMate-AI-Study-Companion/actions/runs/50463412147) passed at 295b5df. Built and tested the Linux image offline, published exact digest sha256:d0b2c49d05cbf870c9f94f03d715203d9e06840ad34413c0939dc3bbcdb5eb12 to the existing private package and verified the read-only manifest and all 14 layer references. Azure API revision sm-stage-api--0000004 is ready, uses the OpenRouter secret reference and a 40-provider-request daily application cap, and retains 0–1 replica scaling. The earlier worker and repair image remains compatible. Synthetic greeting returned a completed answer. Uploaded the 2,338-byte fixture, worker execution succeeded at 08:17:57 UTC, document reached ready with two chunks, and a question about binary search trees returned a 63-character completed answer with two citations. Scoped read-only database check confirmed the stored verification verdict was pass and answer mentioned the left subtree. Delayed budget feed INR 0.0254 against INR 400 alert amount. Synthetic accounts and files remain for test follow-up. Free providers may throttle requests or take longer. Vercel production migration, quiz generation, recovery, scale testing and remaining Phase 5 gates are pending.

## Phase 5 Vercel preview checkpoint

**19 December 2026 IST** | User connected the production domain to Vercel; the public frontend still referenced Hugging Face. User provided the Phase 5 Vercel preview origin `https://rag-pdf-w59c-git-feat-phase-5-azur-bd7bee-study-mate-s-projects.vercel.app`. Azure revision sm-stage-api--0000005 is ready with exactly localhost and this preview in CORS, preview as FRONTEND_URL, and the existing tester IPv4 restriction. OPTIONS registration checks returned 200 for both allowed origins and 400 for an unrelated origin. The model catalog returned 200 with the preview origin and the free Flint default. The preview itself redirected unauthenticated requests, so its bundled API URL and interactive login remain to be verified by a signed-in tester. Preserve the preview origin and local CORS entry on redeployment. Production migration remains pending.

## Phase 5 free model timeout handling

**19 December 2026 IST** | Vercel preview screenshot displayed the Flint selector and an interrupted question. Azure console showed timeout errors. Reproduced a provider failure in the optional refining stage on an empty synthetic course, while a greeting and a separate skills PDF with matching text completed through the existing Azure API, including a citation for the latter. The free Flint catalog reports mandatory reasoning. Increased the OpenRouter rewrite completion allotment to 180 within existing aggregate token quotas and draft stage to at most 28 seconds within the original total turn deadline. Rewrite failure falls back to safe no-evidence or deterministic follow-up search. Optional verifier/reviser timeouts use separate mutable context and never convert a late result into a pass; simple cited draft may be saved with unavailable verification and complex/failed revision uses safe refusal. Full local run passed 110, skipped 31 before the final timeout test; targeted regression run passed 25. New CI and image deployment pending. Provider throttling and required generation timeout remain possible; no real user material was inspected.

**Recovery deployment verification** | [Hosted run 47](https://github.com/PrateekSingh438/StudyMate-AI-Study-Companion/actions/runs/50467172777) passed for 74c2782. Built the staging image from the previously pinned digest with exactly one added runtime layer containing the three changed agent modules. Compared all original layer IDs and verified offline imports, non-root execution and the stage duration. Published the private digest `sha256:49ce356decc689c2d64b3b0b2d8aec3e78a6ac3bdb8b230f3afe2a3c89aa80ed` and verified the read-only manifest and all 15 Linux layer references. Azure revision sm-stage-api--0000006 is ready and preserves Vercel preview CORS, localhost, and 0?1 replicas. Repeated the skills question on an empty synthetic course and confirmed a normal completed response of 48 characters with zero citations. Uploaded a matching synthetic skills PDF to the same course, waited for one ready indexed chunk, then the skills question completed with one citation, 129 characters and verification verdict pass. Delayed billing feed INR 0.0254 against INR 400 alert. Free-tier provider capacity and essential generation timeouts can still vary. Production and its data remain unchanged.

**Free-model latency follow-up** | User preview showed one verified reply and several draft timeouts, including a partial citation. Azure logged draft TimeoutError twice. Gemma 26B and 31B free variants still returned 429. OpenRouter's catalog reports optional reasoning for NVIDIA Nemotron 3.5 Super VL free. With reasoning disabled, a synthetic structured completion and cited stream both finished in about one second locally. Selected the free NVIDIA model with zero-priced routing and mapped retired Flint selections to it. Local provider and agent tests passed; CI and Azure rollout pending. Actual free-provider latency remains variable.

## Phase 5 chat budget diagnosis

**19 December 2026 IST** | Revision `sm-stage-api--0000007` already serves the Nemotron image `sha256:3fc8c37ed37957e938d780ea28203f9921079b93656afa120765d44d448bfa8f` built from `c227b04`. Its synthetic retest passed: the greeting completed, then a grounded question returned one citation with verdict pass. A three-question run completed the first comparison question in 7.0 s with first token at 3.4 s, two citations and verdict pass. The second question returned HTTP 429 `Model budget reached`, as did a fresh account a minute later. The cause is the deployment-wide daily provider cap. `PROVIDER_RPD=40` admits new turns only below 80%, which is 32 provider calls per rolling 24 hours. A grounded turn uses about two to four calls, and earlier staging tests had already used most of today's budget. The cap was chosen below OpenRouter's free tier. Key metadata reports `is_free_tier` true, and the published free-model limit is 50 requests per day below $10 of purchased credits and 1000 per day from $10.

- Changed the 429 detail to distinguish the minute window from the daily window. The frontend chat client now displays the server detail instead of a generic "wait a moment" message. Backend 111 passed with 31 skipped. Frontend TypeScript, lint and 9 unit tests passed. CI, image and Azure rollout for this change are pending.
- Synthetic accounts and knowledge bases from these checks remain in staging. No production change, merge or new Azure resources.
- Next, the user chooses how to raise usable chat capacity. One option is a $10 OpenRouter top-up with `PROVIDER_RPD` raised to about 800. Another is fewer calls per turn on the free tier, or a provider reachable from East Asia. Groq's 403 from Azure may be a regional block, which is unverified. Then roll out this change and retest from the Vercel preview.

## Phase 5 Korea Central staging

**19 December 2026 IST** | The user approved moving staging out of East Asia (Hong Kong). Southeast Asia is outside the subscription's allowed regions: UAE North, Austria East, India South Central, Korea Central and East Asia. India South Central does not offer Container Apps. Korea Central does, and its Container Apps prices equal East Asia's, with Hot LRS blob storage cheaper, so the existing cost estimates remain conservative.

- The template gained optional `groqApiKey` (which takes precedence over OpenRouter, with `PROVIDER_RPM=24` and `PROVIDER_RPD=800`) and `extraOrigins` parameters. The parameter file reads `STAGE_LOCATION` with a default of `koreacentral`. This replaces the manual Portal-only Groq and localhost CORS settings. Bicep and the parameter build passed with dummy inputs.
- Created `rg-studymate-stage-kr`. Validation passed, and what-if reported 20 creates, 7 unsupported role assignments and no modifications or deletions. Deployment `kr-full` succeeded. The API at `sm-stage-api.politeisland-bd57de56.koreacentral.azurecontainerapps.io` runs image `sha256:3fc8c37e…` (from `c227b04`, so without the 429 message change) on the same Neon database and runtime roles, with the Vercel preview and localhost CORS, single-tester-IPv4 ingress, 0–1 replicas and an INR 400 budget.
- **Groq works from Korea.** The 403 seen from East Asia is consistent with a regional block. Synthetic greeting, upload with worker indexing, and a grounded question all succeeded with verdict pass and one citation. A three-question run completed all turns with verdict pass and one or two citations, first text at 6.2–10.0 s and 14.5–15.9 s in total. There were no 429s. Hybrid search takes about 0.70 s, against 0.36 s in East Asia, because of the Seoul–Singapore database distance. Groq answers were also longer.
- East Asia `rg-studymate-stage-ea` is unchanged and serves as the fallback. Delete it after the user confirms the Vercel preview against Korea. Groq's free token budget (about 200k a day, mirrored by `PROVIDER_TPD`) now bounds chat at roughly 40–60 turns a day. Next, set the Vercel Preview `NEXT_PUBLIC_API_URL` to the Korea URL, redeploy the preview, sign in and chat, roll the 429-message image out to Korea, then delete East Asia.

## Phase 5 Korea indexing latency

**19 December 2026 IST** | The user confirmed Vercel preview chat against Korea Central after fixing the branch-scoped Preview `NEXT_PUBLIC_API_URL` (the first redeploy had rebuilt the `main` merge, which uses the general Hugging Face value). The user had merged PR #3 into `main`, so Vercel Production now serves the Phase 5 frontend against the unchanged Production API URL. Production compatibility is unverified.

- The user reported slow indexing. Worker executions took 85–110 s for single small PDFs, nearly all of it a cold start, after a queue poll of up to 30 s. Each execution handled one message and executions are serialized, so N uploads cost N cold starts.
- `1fc1d38` makes the worker drain the queue per execution. It stops after the first empty receive, 25 messages, 300 s of elapsed time (leaving 600 s before the 900 s watchdog for the last document), or SIGTERM drain. Event polling changed from 30 s to 10 s. A new fast test covers the drain limits. Backend 112 passed, 31 skipped. Bicep built.
- Docker push failed with EOF again, so the image was published through the registry API: exact digest `sha256:d658a92bec6efb1abdd6f5219ca6dbcb6b3fb9bae814cf7cf20274545bb47976`, the `c227b04` image plus one layer with `worker.py`, `ratelimit.py` and `cost.py`. Verified offline as UID 10001 with a read-only root. The Korea redeploy succeeded with what-if showing only in-place deploys. The API, worker and repair jobs run this digest, and the worker polls every 10 s.
- Three synthetic PDFs uploaded together were all ready within 63 s of the first upload, in a single 56 s execution. A grounded chat afterwards returned verdict pass with one citation. A single upload still pays one cold start of about 1 minute.
- Pending: hosted CI for `8f9270d` and `1fc1d38`, deleting East Asia `rg-studymate-stage-ea` after the user confirms, and the production decision (Production frontend versus the Hugging Face backend).

## Phase 5 production cutover to Azure Korea

**19 December 2026 IST** | The user confirmed this is a personal project, so existing Hugging Face users and data need not be migrated, and asked to fix production fully.

- Deleted `rg-studymate-stage-ea` after listing its nine resources and confirming there were no locks. `az group exists` returns false. Korea Central is the only Azure deployment.
- Before the cutover, `www.studymate.net.in` and `studymatewc.vercel.app` ran the merged frontend against the pre-Phase-1 Hugging Face backend `32prateek321-studymate-api.hf.space`. That backend lacks `/auth/google/exchange` and `/auth/logout` (missing since PR #1 on 16 December) and streams version 1 events, while the frontend requires `run_started` first (since PR #2 on 17 December). Chat and Google sign-in had therefore been broken on production since those merges.
- `b2aaeb5` makes `testerCidr` optional (empty means public ingress), outputs the environment domain, and adds optional `googleClientId` and `googleClientSecret` that set `GOOGLE_REDIRECT_URI` to `https://<api fqdn>/auth/google/callback`. The Korea API is now public with `FRONTEND_URL=https://www.studymate.net.in` and CORS for www, the apex (which redirects with 308 to www), `studymatewc.vercel.app`, the branch preview and localhost. Preflight returned 200 for each and 400 for an unrelated origin.
- The user replaced the Vercel "Production and Preview" `NEXT_PUBLIC_API_URL` (a Secret entry, which Vercel now rejects for public variables) with a Config entry pointing at Korea and redeployed Production. The served production bundle references only the Korea API.
- Pending: Google OAuth. The user must add the callback redirect URI in Google Cloud and save the client ID and secret to the ignored DPAPI file `backend/.venv/google-oauth.encrypted`, then redeploy and test sign-in. Hosted CI remains unchecked because the repository is private and `gh` is not authenticated. The Hugging Face Space can be paused. A public API costs about $0.22 per awake hour beyond the free grant. Groq's free tier, about 40–60 chats a day, is shared by all users.

**Google OAuth update** | The user added the Korea callback redirect URI to the existing Google OAuth web client and saved the client ID and secret to the ignored DPAPI file. Redeployed revision `sm-stage-api--0000004` with `GOOGLE_CLIENT_ID`, the secret reference `google-client-secret`, `GOOGLE_REDIRECT_URI` on the Korea API host and `FRONTEND_URL=https://www.studymate.net.in`. `/auth/google/login` returned 307 to Google with the expected redirect URI, and Google served its sign-in page without a redirect-URI or client error. Interactive Google sign-in by the user and hosted CI remain to be confirmed.
