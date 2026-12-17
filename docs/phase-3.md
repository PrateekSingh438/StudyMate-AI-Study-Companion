# Phase 3 · Controlled graph foundation

## Rollout and recovery

Alembic revision `003_chat_runs` follows `002_evidence`. It adds an off-by-default flag, a paired conversation/course key and the run ledger. The same application can serve both paths. Existing messages, active index pointers, evidence and the v1 frontend stay in place. Review a backup before applying migrations outside a disposable database.

An operator can enable one course in a local SQL transaction. Bind both parameters to the intended course and owner and check that exactly one row changed. The chat request cannot set this flag, an owner, a tool, a URL or a graph plan.

```sql
UPDATE knowledge_bases SET graph_enabled = TRUE
WHERE id = :kb_id AND owner_id = :owner_id;
```

For rollback, repeat with `FALSE`. To stop all new graph admissions, use the following statement.

```sql
UPDATE knowledge_bases SET graph_enabled = FALSE WHERE graph_enabled = TRUE;
```

Existing runs retain their admission choice. Let them finish or reach the 40-second lease. Check for live runs using the database's UTC time. The next conflicting admission also expires an abandoned lease. The maintenance loop sweeps every 30 seconds. Keep the ledger and the same Phase 3 API running for idempotent replay. A Phase 2 writer cannot observe these leases or reconstruct the request mapping. Stop writers and restore a verified compatible snapshot before any incompatible binary rollback. No destructive downgrade is included.

## Request and publication contract

- POST `/chat/{kb_id}` still accepts the v1 body. Optional `request_id` uses the existing `run_id` character and length constraints. The key defaults to the supplied `run_id`, then a server UUID. If both IDs are sent, `request_id` controls idempotency and `run_id` is echoed for v1 correlation. Use a stable key for retries. The database uses a separate random run ID so different owners can use the same key.
- Authentication, normalized body digest, conversation and regeneration checks, SQL quota charge and slot reservation happen before streaming. A partial unique index fences active turns. A matching completed retry returns a token with the saved answer and a v1 done frame after checking ownership and saved evidence. No inference or generation charge is repeated. A reused key with another payload, active or incomplete request, or superseded answer returns HTTP 409. Refresh history and use a new key for a new attempt. Pre-ledger IDs lack a digest and cannot be safely replayed.
- The user and assistant messages commit together. A regeneration must still match the latest assistant and original question. It replaces only the assistant, in the publication transaction. A lost commit acknowledgement gets a lookup and at most one guarded repeat of that write. The server sends done after commit. A revised or safety replacement uses the existing full-content field.
- On disconnect the stream signals cancellation and conditionally marks the run cancelled. SQL cancellation, lease expiry, JWT expiry, session revocation, changed ownership, course changes or a stale target prevent publication. The terminal database write wins a race with a late disconnect. A native CPU operation or blocked SDK read can finish after cancellation, but cannot publish. Empty reserved conversations stay out of history lists. Deleting the conversation cascades to its runs.
- No persistent graph state, resume, externally supplied plan, cancel endpoint, v2 frames or multi-hop execution. A course flag selects a single-turn LangGraph executor or the direct loop. Both share the same server-defined nodes, strict read contracts, scope checks and SQL commit. Runtime-only data includes questions, provider objects, source text and drafts. Tracing is disabled during graph invocation.

## Limits

Every shipped route uses the simple limits in [budgets.py](../backend/app/agent/budgets.py), including questions that could benefit from a future compound route. The larger profile is unit-tested and unavailable to requesters. The ordered task validator rejects cycles, forward references, excess depth, unknown operations and extra fields. Only one server-created task runs. No planning call is made.

| Limit | Per admitted turn |
| --- | --- |
| Graph steps / node invocations | 16 / 18 |
| Searches / tool entries | 3 / 7, including the optional exam search and validators |
| Search pool / prompt chunks | 40 / 5, serial with one chat retrieval CPU slot per process |
| Rewrites / revisions / checks | 1 / 1 / 2. Follow-ups and empty results share one rewrite |
| Model calls / input per call | 4 / 2,200 |
| Total completion / metered tokens | 1,800 / 5,500, including repeated prompts and reasoning |
| Time | 3 s admission, 40 s turn with 3 s reserved for publication. Each stage is clipped to the remaining allowance |

The SDK has automatic retries disabled. A transient failure creating a response can use one additional metered attempt before streaming. The stage deadline continues and authorization is checked again. Missing usage leaves the maximum charged. A valid draft reserves room for a verifier call before streaming. Failed checks permit one buffered revision only when rechecking fits. A failed revision falls back to the canonical refusal. Unavailable checks cannot confer a passing badge.

The rolling SQL limits in [the environment template](../backend/.env.example) use the review's planning assumptions of 10 requests and 8,000 tokens per minute, 100 requests and 200,000 tokens per day. These are configurable ceilings. Admission leaves 20% headroom. Provider reservations include a separate hold for the next verification and apply across accounts and other model callers. Check actual entitlement before any live trial.

Both prompts use the same bounded excerpts. The API image caches the checksum-verified o200k vocabulary at build time. Without a configured cache, the server uses conservative UTF-8 byte counts plus framing. This can shorten excerpts or decline long inputs earlier. No tokenizer download is needed at request time. For local development install the pinned requirements and cache the vocabulary once in the virtual environment, from `backend/` in PowerShell.

```powershell
$env:TIKTOKEN_CACHE_DIR = (Resolve-Path .venv).Path + "\tiktoken"
.\.venv\Scripts\python -c "import tiktoken; tiktoken.get_encoding('o200k_base')"
```

## Offline verification

Use the [disposable PostgreSQL setup](phase-1.md#reproduce-locally) and the [Phase 2 model cache and benchmark](phase-2.md#reproduce-locally). Keep the test URL and tokenizer cache in the same shell. The fast suite also runs without cached models. Run from `backend/` with the virtual environment active.

```sh
python -m pytest -q -m fast
python -m pytest -q -m postgres
python -m pytest -q -m retrieval
python -m pytest -q -m "agent or contracts"
python -m app.eval.windows
python -m app.eval.run_eval --suite historical --offline
python -m app.eval.run_eval --suite hybrid --offline
python -m app.eval.parity --offline
```

The seeded HTTP test exercises synthetic chat, retrieval and refusal cases in both orders. The larger [replay](../backend/app/eval/parity.py) uses the bundled 86 labels, one disposable course, real cached BGE and MiniLM, pgvector and English full-text retrieval. Seed 438 shuffles questions and arm order. It invokes SQL admission, the v1 generator and publication, compares all frames except generated IDs and compares counters. It stubs provider output, reported token usage and quota charging to avoid benchmarking throttles. SQL quota races are tested separately. Every benchmark question must use exactly two calls, draft and verifier. The replay fails on any missing terminal event, arm difference or changed top-three miss set.

Timings start before admission and end at the first content frame and committed done. The first pair is reported separately after indexing. The remaining 85 pairs form the warm sample. See [the handoff](../progress.md) for measurements. The replay cannot establish live generation quality, human citation accuracy, browser latency, cold cloud behavior or multi-hop benefit.
