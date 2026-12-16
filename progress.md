# StudyMate progress and chat handoff

**Updated 16 December 2026 · Phase 2 underway on feat/phase-2-retrieval**

## Start here

Phase 2 branched from 2ddb1fb. Remote main now includes Phase 1 via 2199733. The last verified implementation is `e43bace` on [feat/phase-1-stabilization](https://github.com/PrateekSingh438/StudyMate-AI-Study-Companion/tree/feat/phase-1-stabilization). At Phase 1 handoff, `main` is still at `fd78def` and lacks Phase 1. Production has not been upgraded.

1. Check `git status --short --branch`, `git log -5 --oneline` and the remote branches. Preserve existing edits. Check `git merge-base --is-ancestor e43bace HEAD` before building on this checkout.
2. For Phase 2, resume its branch if one exists. Otherwise branch from the latest Phase 1 tip including this file. Suggested name is `feat/phase-2-retrieval`. If Phase 1 has since been merged, verify the implementation is present before using `main`.
3. Read [the architecture review](StudyMate-Architecture-Review.md), especially sections 14, 20 and 21, plus [the rollout notes](docs/phase-1.md). The audit describes the original tree. Check the current code before treating a finding as open.
4. Work on the requested phase only. Use focused commits with plain, specific messages. Push the phase branch and verify the remote SHA. Update this file using the checklist below.

## Phase tracker

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Stabilize the current application | Implemented and locally verified. Release pending |
| 2 | Retrieval reliability and benchmark | Local acceptance checks underway |
| 3 | Controlled graph foundation | Planned after Phase 2 contracts stabilize |
| 4 | Multi-hop reasoning, persistence and live experience | Planned after Phase 3 |
| 5 | Azure staging and storage | Planned after lifecycle and retrieval gates |
| 6 | Production cutover and validation | Planned after staging and release approval |

## Phase 2 brief

Historical hit and MRR reproduced. SQL recovered 86/86 candidates and 84/86 top-three files. 52 tests passed with evidence reload and filtered PostgreSQL rollback. 50 tests passed after retrieval fixes on SQLite and PostgreSQL. Five new regression tests failed before fixes, including the 260-word case.

**Goal** — make retrieval changes measurable and keep every citation traceable to its source page after a chat reload.

- [x] **Freeze the baseline first.** Inspect `backend/app/eval/{run_eval.py,corpus.py,dataset.json}`. Add an explicit offline mode before running the evaluator. The current runner can call Groq when a key is configured and overwrite local results. Preserve the historical corpus, labels, model revisions, settings and results.
- [x] **Write failing retrieval tests.** Start with the 40-word overlap plus 220 compound identifiers from audit item 16. Cover token limits including source prefixes, OCR, formulas, Unicode, page boundaries and long sentences. Keep the 220-word chunk and 40-word overlap as the control.
- [x] **Fix retrieval and routing.** Inspect `backend/app/rag/{chunker,store,hybrid,retriever,query_router}.py` and `backend/app/routers/chat.py`. Test duplicate backfill, filtered courses, rare terms, mixed recap and study questions, and standalone follow-ups. Separate duplicate, score-floor and top-k counts.
- [x] **Preserve evidence.** Version the index and message metadata with additive migrations and legacy readers. Keep document, page, source version, citation mapping and exam links through reload. Test deleted sources and wrong-owner access. Preserve existing SSE token and done events. Reuse the Phase 1 revision recheck and neutral verification state.
- [ ] **Measure both paths.** Compare the frozen historical suite with the application’s hybrid retrieval on disposable PostgreSQL with pgvector and full-text search. Record exact-search reference results, retrieval failures, sample counts, latency and configuration. Have `frontend/app/benchmark/page.tsx` display a versioned result artifact with provenance. Keep the old index available for rollback.

**Acceptance targets from the review** — the historical 86-question, 18-document suite with reranking reported hit@3 / MRR@3 of 0.988 / 0.959 at 120 words and 0.977 / 0.917 at 220 words. Reproduce within 0.002 and investigate changed query IDs. These are historical file-level scores. Measure SQL candidate recall separately against the 0.95 target. Report any missing evidence or failed gates.

The following Phase 2 commands are **proposed**. Implement the marker and CLI flags before using them from `backend/`.

```sh
python -m pytest -q -m retrieval
python -m app.eval.run_eval --suite historical --offline
python -m app.eval.run_eval --suite hybrid --offline
```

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
