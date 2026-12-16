# StudyMate progress and chat handoff

**Updated 16 December 2026 · Phase 3 in progress · Hosted CI unconfirmed**

## Start here

Resume `feat/phase-3-graph-foundation` from verified local and remote Phase 2 tip `5630da6`. That handoff changes only this file after `8afe401`. Main was at `2199733`. Keep local agent settings untracked.

1. Check `git status --short --branch`, `git log -8 --oneline`, remote tips and `git merge-base --is-ancestor 8afe401 HEAD`. Preserve local .agents settings.
2. Check the phase pushes in GitHub Actions with an account that can see this repository. Review the [benchmark, scope and rollback](docs/phase-2.md) against architecture sections 14, 20 and 21 before any release decision.
3. Keep the phase branch separate. Do not merge, provision or deploy without authorization. A push to main can deploy the frontend independently.
4. Update the checklist below at every phase handoff. Use focused commits and verify the pushed SHA.

## Phase tracker

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Stabilize the current application | Implemented and locally verified. Release pending |
| 2 | Retrieval reliability and benchmark | Implemented and locally verified. Hosted CI unconfirmed |
| 3 | Controlled graph foundation | In progress on dedicated branch |
| 4 | Multi-hop reasoning, persistence and live experience | Planned after Phase 3 |
| 5 | Azure staging and storage | Planned after lifecycle and retrieval gates |
| 6 | Production cutover and validation | Planned after staging and release approval |

## Phase 3 implementation checklist

- [x] Confirm Phase 2 remote base, implementation and local baseline. 50 fast tests passed and 71 cached model windows passed. Actions API returned 404.
- [x] Fence chat admission and publication in SQL. The two new contract tests failed before implementation. 13 focused tests passed with the new ledger in `e0b430f`. API integration and concurrency checks follow.
- [x] Add per-stage and per-turn metering, rolling SQL provider limits and one guarded transient retry. Historical reranking reproduced .988/.959 and .977/.917 offline.
- [x] Bound direct and graph execution and preserve SSE v1. Three API and tool cases failed before wiring dispatch. Seed 438 replay and synthetic cycle, scope, disconnect and revision tests passed. Local fast 69 and PostgreSQL 7 passed including 100 two-writer interleavings. Frontend lint, TypeScript, 7 tests and build passed.
- [x] Compare frozen retrieval results. All historical and SQL file ranks matched Phase 2, including 86/86 SQL candidate hits and 84/86 hit@3.
- [x] Expand parity to the full 86-question SQL corpus. The first replay found that question 78 could exceed the verifier input window. Count both templates when packing, reserve the full answer and recheck access before a provider retry. All 86 pairs matched on rerun. Full local suite passed 83 tests including a lost commit acknowledgement.
- [x] Exercise explicit source filters, stale worker cleanup and SQLite write locking. Reuse a migrated empty template for isolated API tests. Final marker checks passed with the cached GPT vocabulary. Fast 77, PostgreSQL 8, retrieval 11 and agent or contracts 29, with overlap across markers.
- [ ] Document recovery and verify remote SHA. Keep graph off by default. No Azure, live inference, checkpoints or deployment.

## Phase 2 implementation checklist

Historical hit and MRR reproduced. SQL recovered 86/86 candidates and 84/86 top-three files. 52 tests passed with evidence reload and filtered PostgreSQL rollback. 50 tests passed after retrieval fixes on SQLite and PostgreSQL. Five new regression tests failed before fixes, including the 260-word case.

**Goal** — make retrieval changes measurable and keep every citation traceable to its source page after a chat reload.

- [x] **Freeze the baseline first.** Inspect `backend/app/eval/{run_eval.py,corpus.py,dataset.json}`. Add an explicit offline mode before running the evaluator. The original runner could invoke Groq and overwrite local results. Preserve the historical corpus, labels, model revisions, settings and results.
- [x] **Write failing retrieval tests.** Start with the 40-word overlap plus 220 compound identifiers from audit item 16. Cover token limits including source prefixes, OCR, formulas, Unicode, page boundaries and long sentences. Keep the 220-word chunk and 40-word overlap as the control.
- [x] **Fix retrieval and routing.** Inspect `backend/app/rag/{chunker,store,hybrid,retriever,query_router}.py` and `backend/app/routers/chat.py`. Test duplicate backfill, filtered courses, rare terms, mixed recap and study questions, and standalone follow-ups. Separate duplicate, score-floor and top-k counts.
- [x] **Preserve evidence.** Version the index and message metadata with additive migrations and legacy readers. Keep document, page, source version, citation mapping and exam links through reload. Test deleted sources and wrong-owner access. Preserve existing SSE token and done events. Reuse the Phase 1 revision recheck and neutral verification state.
- [x] **Measure both paths.** Compare the frozen historical suite with the application’s hybrid retrieval on disposable PostgreSQL with pgvector and full-text search. Record exact-search reference results, retrieval failures, sample counts, latency and configuration. Have `frontend/app/benchmark/page.tsx` display a versioned result artifact with provenance. Keep the old index available for rollback.

**Acceptance targets from the review** — the historical 86-question, 18-document suite with reranking reported hit@3 / MRR@3 of 0.988 / 0.959 at 120 words and 0.977 / 0.917 at 220 words. Reproduce within 0.002 and investigate changed query IDs. These are historical file-level scores. Measure SQL candidate recall separately against the 0.95 target. Report any missing evidence or failed gates.

Run from `backend/` with the disposable URL and cached models described in [Phase 2](docs/phase-2.md).

```sh
python -m pytest -q -m retrieval
python -m app.eval.windows
python -m app.eval.run_eval --suite historical --offline
python -m app.eval.run_eval --suite hybrid --offline
```

## Phase 2 record

**16 December 2026** · Base `2ddb1fb`. Implementation commits `10abb65`, `7cee2a7`, `36145e7`, `2d14d21`, `a791330` and `8afe401` pushed to feat/phase-2-retrieval. No merge, deployment, cloud provisioning, paid inference or Azure spend. The disposable local database was stopped.

- **Retrieval** uses 220 words, up to 40 overlap, both pinned tokenizers, a bounded title and 96 query tokens for reranking. Mixed recap questions retrieve. Short standalone topics avoid rewriting. Unicode lexical matching and duplicate, floor and limit counts are separate. Small filtered scopes use exact search. Short approximate lists retry exactly.
- **Evidence** uses Alembic `002_evidence`, document source IDs, active index versions and versioned message evidence. Legacy snippets survive. The drawer aborts obsolete requests. Reload checks source ownership, page and version. Verification keeps one independently rechecked revision or neutral status. Token and done events remain compatible.
- **Local checks** passed with zero skips. Fast 50 in 17.65 s after reducing bcrypt rounds only for synthetic accounts (previously 29.38 s). PostgreSQL 6. Retrieval 11 overlapping those suites. Both cached models passed 71 final chunks. Frontend lint, TypeScript, 7 tests and Next production build passed. Model-backed retrieval was real. Chat providers were mocked. Docker images and live OAuth/Groq were not revalidated. No ten-run timing series was collected.
- **Measured results** in [results-v1.json](frontend/app/benchmark/results-v1.json) reproduce all four historical rows within .002. Reranked 120 and 220 hit/MRR were .988/.959 and .977/.917. Hybrid SQL on the single bundled course achieved 86/86 candidate hits, 84/86 hit@3, .917 MRR@3 and 86/86 hit@5. No failures or empty lists. Warm median/p95 2.37/2.62 seconds. No top-three rank changes against the reproduced 220 run. The control replays Phase 1 selection on the exhaustive shared pool. Prior aggregate results lack query-level IDs. Forced HNSW overlap was .86625 on a separate synthetic stress run, versus 1.0 served. Larger labeled courses, page-level adjudication and live answer quality remain unmeasured.
- **Hosted CI** unknown. GitHub connector and public Actions API returned 404 and the local GitHub CLI was signed out. Check all jobs before merge. Local success cannot establish hosted status.
- **Rollback** switch only documents with retained version 1 chunks back to that pointer and matching count under Phase 2. Restore a matching backup for the older app. See [compatibility notes](docs/phase-2.md#compatibility-and-rollback). The original local results file was preserved.

## Next chat

Resume the Phase 2 branch and check hosted CI first. Keep the 220/40 control, candidate recall ≥.95, historical tolerance .002 and no more than one percentage point hit@3 regression. Keep larger-course evidence separate from this small file-level benchmark. Wait for explicit scope before moving to another phase.

## Phase 1 record

**16 December 2026** — Ten implementation commits from `445a25b` through `e43bace`. The initial seven regression cases failed as expected. All passed after the fixes.

| Area | Current state |
| --- | --- |
| Models | Groq still serves GPT-OSS 20B by default and 120B as an option. BGE embeddings and MiniLM reranking load lazily. |
| Access | Browser-bound Google sign-in, one-use exchange, SQL quotas, owner checks, session revocation and short-lived in-memory tokens. Refresh requires signing in again. |
| Data | SQLAlchemy, PostgreSQL with pgvector, local SQLite and Alembic revision `001_stabilize`. Source bytes stay in SQL. Leases guard indexing and publication. No storage migration occurred. |
| Answers | Strict verifier output, one checked revision, neutral unavailable state and protection against incomplete or stale regeneration. |
| Checks | 41 fast backend tests, 4 disposable PostgreSQL tests and 4 frontend tests passed locally. Lint, TypeScript, Next.js production build, Compose validation and both clean Docker builds passed. |

**Still open** — Hosted CI status was unavailable. Live Google OAuth and Groq account support remain unverified. Existing Google users need verified identity linking before rollout. Review [release and rollback steps](docs/phase-1.md) before touching a live database. A push to `main` can deploy the frontend independently of the API.

## Checks and constraints for every phase

- From `backend/` run `python -m pytest -q -m fast` and `python -m pytest -q -m postgres`. Follow [the disposable database setup](docs/phase-1.md#reproduce-locally). Count skips separately. Use the full ML dependencies for real local retrieval measurements.
- From `frontend/` run `npm run lint`, `npx tsc --noEmit`, `npm test` and `npm run build`. Follow local frontend instructions before editing Next.js code. See [CI](.github/workflows/ci.yml) for dependency installation and image builds.
- The user has **$100 in Azure for Students credits over 12 months**. Phase 1 used $0 in Azure credits. Phase 2 should run locally. No storage vendor change has been selected. Keep paid inference, cloud provisioning, live migration and production deployment outside Phase 2.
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
