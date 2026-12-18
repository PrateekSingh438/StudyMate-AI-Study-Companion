# Phase 5 | Storage and synthetic Azure staging

**18 December 2026. East Asia staging started.** The branch is `feat/phase-5-azure-staging` from Phase 4 `528dd7e`. Hosted run 39 passed for image source `07bf0a1`. See the [deployment record](../progress.md#phase-5-east-asia-deployment) for cloud checks and outstanding [staging gates](#staging-gates). Reconcile delayed charges in Cost Management. Production, live inference and Phase 6 remain outside this staging window.

## Storage and lifecycle

SQL remains authoritative for access, job state, active chunks, chat history and quizzes. Keep both course fields `graph_enabled` and `multi_hop` false. Use the existing direct answer path, 220/40 retrieval control and bounded verifier. Preserve the existing checkpoint reader when draining any old runs. The [Phase 4 evaluation](phase-4.md) gained 4.21 percentage points against a required ten.

| Setting | Behavior |
| --- | --- |
| `STORAGE_BACKEND=postgres` | Default. Store new originals in DocumentFile in the transaction that publishes metadata and the outbox. |
| `STORAGE_BACKEND=local` | Exclusive files below `UPLOAD_DIR/objects`. Persist and protect the directory alongside backups. Never use ephemeral storage as the only original. |
| `STORAGE_BACKEND=azure` | Private `BLOB_CONTAINER=originals`. Use the account name in `AZURE_ACCOUNT` and the assigned identity client ID in `AZURE_CLIENT_ID`. No account keys in hosted mode. |
| `READ_PREFERENCE=legacy` | Prefer retained SQL bytes. Read a legacy disk copy only for eligible legacy rows. External-only rows use their recorded adapter. |
| `READ_PREFERENCE=verified` | Check external version, size and SHA-256. Permit verified legacy fallback for unavailable storage. Denied access, unexpected ETag and corrupt bytes fail closed. |
| `QUEUE_BACKEND=inline` or `azure` | Default local background execution or a separate queue consumer. Both use the same SQL claims. Azure uses `QUEUE_NAME=ingest`. |

An authenticated multipart POST to `/kb/{kb_id}/documents` accepts notes or exam material. Callers can reuse one random `Idempotency-Key` across network retries. A matching repeat returns the same record. Changed input or a deleted key gives 409. Omitting the header preserves independent uploads. GET on the collection returns status. Under `/{doc_id}`, POST `/page/{page}` serves a private PNG, GET `/download` serves a no-store attachment, POST `/retry` starts a fresh generation and POST `/wake` requests redelivery of pending work. No browser SAS or public Blob URL is issued.

The API limits multipart transport, checks signatures and validates external formats in a child process before reserving space. The SQL path also checks the parser during ingestion. Limits are 25 MiB per original, 100 MiB per user, 3 GB overall (1 GB in staging), 200 pages, 100 OCR pages, 20 million decoded pixels per page and two million extracted characters. PDF, JPEG, PNG and WebP are supported. Preview and format probes have a 20-second deadline. Full extraction gets 600 seconds, with Linux child limits of 2 GiB address space and 96 MiB per output file. Skipped OCR coverage is explicit.

[Originals](../backend/app/storage/originals.py) reserve pending external bytes under a transaction lock. Keys have four opaque components for tenant, course, document source and object version. An exclusive create is followed by conditional read-back, size and hash checks. A second transaction rechecks session, owner, course and reservation, then attaches location, MIME, bytes, SHA-256, ETag, source and ingest generation with the job. The SQL reservation covers failure between PUT and commit. Reconciliation retries abandoned objects after 24 hours and checks for live references before removing anything. There is no blanket lifecycle deletion of originals.

## Delivery and repair

1. One SQL outbox row per document records the owner, immutable source, current ingest generation, availability and notification sequence. After commit the API sends just `{"job":"<opaque id>","generation":1}`. The integer identifies the outbox sequence. The worker resolves all other details in SQL. Listing documents retries unsent work.
2. Each worker receives at most one message. The database admits only one live ingestion globally, even across overlapping executions. Up to 50 documents may be processing. A 120-second claim, random fencing token, source and owner guard the active generation. Every 30 seconds an independent heartbeat updates visibility, replaces the pop receipt and renews SQL ownership. The worker checks again before publication and rolls back suspect writes.
3. Chunks, active index, coverage and terminal state commit together. ACK follows commit. A lost ACK or stale delivery can be consumed safely. Invalid message shapes are discarded without logging payloads. A lost claim or uncertain commit leaves the delivery for recovery. SIGTERM stops new work and fences publication. The job watchdog and platform timeout are 900 seconds.
4. Transient failures get three total attempts, delayed 30 then 120 seconds. A busy global slot defers delivery without consuming an attempt. Platform retry limit is zero. Check the outbox quarantine code and sanitized document status. Fix the underlying issue before a fresh retry. Changed authority is quarantined and cannot be rebound by repair.
5. Run `python -m app.jobs.reconcile` for immediate recovery with the repair identity. The six-hour sweep retries missed sends and notifications older than 16 minutes, adopts recoverable jobs, expires leases, clears expired checkpoints and drains due deletions. An API crash before dispatch can cost a full sweep interval plus startup. For a single pending file use its authenticated wake route. Inspect backlog daily and repeat repair if the bounded batches leave overdue work.

The inline API runs local maintenance every 30 seconds. Azure mode disables that loop. Liveness and startup do no SQL. Readiness caches the schema check for 300 seconds on success and 30 seconds on failure. Sixty local requests to the three probes used one SQL lookup. At zero replicas only scheduled work should wake an idle database. Measure real Neon wake duration, pool waits and CU-hours during staging. Pool limits are three plus one overflow connection for the API and one per job, with two-second connect and pool timeouts.

## Local development

Use synthetic files, an empty provider key and a fresh signing key. Install `requirements.txt` and `requirements-test.txt` from `backend/` into an isolated environment. Use the [disposable pgvector setup](phase-1.md#reproduce-locally) for `STUDYMATE_TEST_POSTGRES_URL` ending in `/studymate_test` on loopback. Keep application data separate from this disposable test DB. Set a generated `SECRET_KEY` in the ignored root Compose environment. The default Compose stack uses SQL originals and inline processing. For standalone Azurite, run from the repository root.

```sh
docker compose --profile emulator config --quiet
docker compose --profile emulator up -d azurite
docker build -t studymate-api:verify backend
az bicep build --file infra/azure/main.bicep
```

The emulator profile binds Blob and Queue only to loopback. For tests set `STUDYMATE_TEST_AZURITE=1`. Tests create temporary containers and queues. For manual development run the API and jobs on the host with a shared disposable application DB, `AZURITE=true`, `STORAGE_BACKEND=azure` and `QUEUE_BACKEND=azure`. The SDK then uses a fixed emulator-only test account on 127.0.0.1 ports 10000 and 10001. A separate container's loopback will not reach the host emulator. From `backend/` with these settings, create the two resources once on a fresh emulator.

```sh
python -c "from app.storage.azure import container, queue; container().create_container(); queue().create_queue()"
python -m alembic upgrade head
uvicorn app.main:app --workers 1 --no-access-log
```

After a synthetic upload run `python -m app.jobs.worker` with `PROCESS_ROLE=worker` in a second terminal. Repeat once per notification. For the sweep use `PROCESS_ROLE=repair`. A successful empty poll exits normally. The API process uses `PROCESS_ROLE=api`. Stop the disposable emulator after use. Never enable Azurite on Azure.

## Migration, deletion and rollback

Quiesce changes for the baseline inventory. Check the current revision, owner relationships, orphan rows, vector counts, active versions and the ability to restore the backup. Run one privileged, transaction-locked Alembic upgrade through a direct connection. Hosted processes have `AUTO_MIGRATE=false`. Revision `005_storage` extends `004_recovery` with owner/course storage IDs, nullable document metadata, reservations and tombstones. `006_outbox` adds a cascading outbox. No content, embedding or checkpoint rewrite is needed. Preserve the additive schema on rollback.

Use the compatible reader before enabling any new backend. The following commands target only isolated synthetic data. Keep each manifest encrypted and private.

```sh
python -m app.jobs.backfill --destination local --manifest inventory-1.manifest
python -m app.jobs.backfill --destination local --apply --manifest copy-1.manifest
```

- Each call covers up to ten rows or 50 MiB. Supply the last successful `cursor` with `--after` and a new path until `more` is false. Inventory is dry by default. Review counts, bytes and each exception. On an interrupted batch replay from its preceding cursor. Existing object rows are verified on apply. Use a new manifest even on retry. Only use destination `azure` against Azurite or after separate cloud authorization.
- Compare scanned, eligible, copied, verified, verified bytes and exceptions to the snapshot. Investigate failures before advancing. Missing bytes need recovery or re-upload. Demo markers are snippet-only. Hold unsupported or oversize cases explicitly. Before attaching a new object the copier rechecks the owner, course, source, generation, deletion receipts and original hash. It does no embedding. Compare sampled previews, OCR coverage, retries, search and deletes. Switch verified reads gradually only when all eligible bytes match.
- DELETE on a document removes active evidence, originals in SQL, associated jobs and course checkpoints and records cleanup in the same transaction. Course purge covers attempts and dependent history. Previously saved answers may retain citations under the [existing policy](phase-2.md). DELETE `/auth/me/data` retains the account. DELETE `/auth/me` also removes the account and associated grants. Opaque deletion receipts guard replay. Drain external and disk cleanup within 24 hours, retry failed removals and inspect overdue reservations daily.
- Encrypt a consistent SQL backup, matching external originals, checksums and the manifest. Export the latest deletion journal separately with `python -m app.jobs.restore latest.journal` and refresh it after deletions using a fresh path. Keep receipts available for every restorable backup. On restore isolate the DB and storage, deny writers, verify the newest journal is complete and run `python -m app.jobs.restore latest.journal --isolated-restore` **against the isolated copy only**. Reconcile, verify counts and hashes, check deleted objects cannot be read, and sample preview, retrieval and re-ingestion before reconnecting. Fail closed if receipts are unavailable. Confirm and disclose actual backup expiry before launch. LRS alone cannot recover a deleted original.
- For rollback, stop new runs, drain or fence workers, retain the queue and restore the last compatible image digest for every role. Set `STORAGE_BACKEND=postgres` and `READ_PREFERENCE=legacy`. Keep Blob access and cleanup for external-only rows. Use inline processing only after disabling independent consumers and verifying the replacement process can read every original. An older SQL-only app requires a verified reverse copy first. Retain legacy bytes for at least 14 days after any future approved cutover. Retirement always requires separate explicit authorization. No bulk retirement command is provided.

## Proposed Azure footprint

[Templates](../infra/azure/main.bicep) target a new, dedicated synthetic staging resource group. The default prefix is `sm-stage`. The student subscription permits East Asia and excludes Central India. Both templates default to East Asia. Measure the route to Neon and browser first. An extra 50 ms per SQL round trip adds 150 ms for three sequential calls. Reprice the alternative if location policy or latency favors Singapore.

| Component | Staging configuration |
| --- | --- |
| Environment | One [workload profiles environment](https://learn.microsoft.com/en-us/azure/templates/microsoft.app/2026-07-01/managedenvironments) with only the Consumption profile. Console JSON and platform metrics, no paid log destination. |
| API | Single active revision, 0 to 1 replicas, 2 vCPU and 4 GiB, HTTP scale target 2, TLS ingress on port 8000 restricted to the tester CIDR. Exact preview CORS origin. Startup and readiness every 5 s with 30 and 3 failures respectively. Liveness every 30 s with 3 failures. |
| Ingestion | [Event job](https://learn.microsoft.com/en-us/azure/container-apps/jobs), 2 vCPU and 4 GiB, one message per execution, 30 s queue polling, target 1, 0 to 1 executions per interval, one replica, 900 s deadline. |
| Repair | UTC cron `0 */6 * * *`, 0.25 vCPU and 0.5 GiB, one replica, 300 s deadline. Both jobs disable platform retries. |
| Storage | One Standard LRS StorageV2 account named with a deterministic suffix, Hot tier, private originals container and ingest queue. HTTPS, minimum TLS 1.2, anonymous and shared-key access disabled. No cross-tenant replication, Blob versioning or soft delete. Access uses authenticated public service endpoints. No Private Link. |
| Identities | Four user-assigned [managed identities](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity), six custom roles, seven grants scoped to the individual container or queue. |
| Budget | This subscription reports INR. The monthly staging alert amount is ₹400 with actual and forecast email thresholds at 50%, 80% and 100%. Verify the billing currency and adjust the budget module before reuse. Alerts do not stop spending. |

Before starting jobs, read the environment with API version `2026-07-01`. Require `environmentMode=WorkloadProfiles`, `provisioningState=Succeeded` and only the Consumption profile. The older API omitted the mode, and Express also reported a Consumption profile. Express rejected both jobs. A mode change can temporarily archive the API. Recheck its hostname, ingress and readiness after the operation finishes. Omit the log destination when disabled. Azure rejected the literal string `none`.

Use the [Microsoft storage permission matrix](https://learn.microsoft.com/en-us/rest/api/storageservices/authorize-with-azure-active-directory) to test both allowed and denied operations. The API has new-Blob add and read, plus message add. The worker reads originals and processes messages. Receipt rotation also requires message write, which can send messages. Repair can delete objects and send notifications. The scaler reads queue metadata. Its identity is attached to the worker job for scaling. The application selects its own client ID. Verify the effective access of both attached identities, duplicate-create behavior and the absence of broad inherited grants.

Keep Neon PostgreSQL with pgvector and Vercel. Use separate synthetic credentials, TLS certificate verification, pooled URLs for each runtime role, a direct privileged migration connection and a private GHCR digest pinned by SHA-256. Restrict SQL grants by role. The API needs application CRUD, the worker needs scoped document, job and chunk operations, and repair needs deletion work, lease and checkpoint maintenance. No runtime DDL. Validate all grants in staging. Keep credentials in [ACA secret references](https://learn.microsoft.com/en-us/azure/container-apps/manage-secrets). No live model or OAuth secret is configured in these templates. No ACR, managed database purchase, Redis, AKS, dedicated compute or telemetry exporter.

[Staging parameters](../infra/azure/staging.bicepparam) read `STAGE_` variables for tester CIDR, image digest, frontend origin, registry user and read-only token, API/worker/repair databases, signing key, alert email and the UTC first of the budget month. Supply values through a protected environment. Never persist resolved parameter output in a repository, CI artifact or log. Verify the private registry license terms for BGE, MiniLM, OCR and tokenizer distribution before publishing. Rotate leaked secrets and invalidate sessions before restoring service.

## Cost and shutdown

Public USD retail inputs checked for East Asia on 18 December 2026 with the [Microsoft Retail Prices API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices). Re-query Consumption product, region, meter, unit and tier before an authorized run. No account eligibility or remaining allowances were verified.

- [Active compute](https://learn.microsoft.com/en-us/azure/container-apps/billing) costs $0.000024 per vCPU-second plus $0.000003 per GiB-second in East Asia. That is **$0.216/hour** for each running API replica or worker and **$0.027/hour** for repair. Southeast Asia is $0.3024/hour at 2/4. Include startup, overlapping revisions and cooldown. One equivalent hour is one hour of 2/4 or eight hours of repair.
- Allow $0.40 per million requests, [Hot LRS](https://learn.microsoft.com/en-us/azure/storage/blobs/blob-storage-estimate-costs) at $0.024 per GB-month plus $0.05/10k writes and $0.004/10k reads. [Queue](https://azure.microsoft.com/en-us/pricing/details/storage/queues/) costs $0.004/10k operations and $0.045/GB. Thirty-second polling alone can generate 86,400 checks per 30 days. Include updates, sends and ACKs. Price all [egress](https://azure.microsoft.com/en-us/pricing/details/bandwidth/) conservatively at $0.12/GB. Keep [paid log ingestion](https://azure.microsoft.com/en-us/pricing/details/monitor/) off. Reprice at $4.03 per excess GB if later approved.
- Each scenario below includes a full month of storage, 1,000 writes, 10,000 reads, 90,000 queue operations, 0.001 GB queued, 30,000 HTTP requests and zero exported logs. The forecast assumes no tax, no paid external plans and no unlisted extras. Count retained copies and backups in capacity planning.

| Scenario | Equivalent hours | Stored / outgoing GB | Estimated USD |
| --- | ---: | ---: | ---: |
| Supervised staging window, no grants | 8 | 1 / 1 | **1.93 total** |
| Conservative recurring ceiling, no grants | 20 | 3 / 4 | **4.93/month, 59.15/year** |
| 35 hours without grants, disallowed | 35 | 3 / 4 | 8.17/month |
| 35 hours with full shared compute, HTTP and egress allowances verified | 35 | 3 / 4 | 2.28/month |

The staging window would use about 1.93% of a reported $100 credit. Keep it inside the $12 Phase 5 ceiling. Reserve $8 for Phase 6. Recurring use plus the entire $20 release envelope gives $79.15 planned, below $80 with $20 contingency. The ceilings confer no spending authority. Track experiments separately and avoid stacking a full window on top of a full regular month. With constrained grants use owner-only access, 1 GB and at most 20 equivalent hours. Reconcile every day, before and after each test and more frequently during a window.

**Enforcement.** [Runtime controls](../backend/app/cost.py) use operator-supplied `COMBINED_HOURS`, `TERM_SPEND_USD`, `FORECAST_USD`, `VERIFIED_GRANTS` and `SUSPENDED`. They do not poll Azure billing. Refresh all roles together, rounding meters up for the Bicep integer inputs. Defaults assume zero prior use and no grants. Do not leave a pilot unsupervised. Check actual CPU and memory seconds across all apps, jobs and revisions. Only count unused subscription-wide grants. The optional model assumes 180k vCPU-s, 360k GiB-s, 2M HTTP requests and 100 GB egress are all still available. Without those grants cap at 20 h. With verified grants curtail demos at 40 h, pause ingestion and generation at 45 h, freeze general admissions at 47 h. Freeze earlier at a $5 projection, $80 cumulative or suspension. Track actual credit at $40, $60, $75 and $80. [Budget notifications](https://learn.microsoft.com/en-us/azure/cost-management-billing/costs/tutorial-acm-create-budgets) can be delayed and cannot stop resources.

SQL reserves 3,400,000 KiB per UTC month for file transfers, including uploads, copies and preview/download responses. Independently account for storage retries, database traffic and prompts. Per-minute account limits include ten ingestion operations and thirty previews/downloads. Track queue depth and oldest job, quarantine counts, successful completions, receipt churn, throttling, database capacity and failed cleanup. The API samples 5% of ordinary successful requests and records failures. Ingestion and reconciliation emit elapsed time, queue delay or backlog, attempt, CPU, cgroup memory where available and estimated cost. Suppress SDK and access logs. Never collect prompts, bytes, filenames, bearer tokens, raw provider messages or personal fields. Limit diagnostic retention to seven days where configurable.

Before use verify Neon plan and region. Keep below 70 CU-hours, 700 MB and 3.5 GB outgoing per month or lower verified plan limits. Check GHCR, Actions and Vercel eligibility, disable paid overages and stop if free capacity is exhausted. Provider defaults cap calls at 10/minute and 100/day, tokens at 8k/minute and 200k/day with 20% admission reserve. No provider use without separate permission and verified remaining quota.

**Emergency stop.** At unexpected spend, unhealthy redelivery, missing meters or the authorized window limit, switch the staging frontend to maintenance, set suspension, block new traffic, disable event and scheduled triggers, stop ongoing executions and deactivate serving revisions. Confirm zero running replicas, jobs and new wakes. A 429 alone can still incur charges. Preserve private data and the deletion journal, account for continuing storage and delayed charges, and require review before restart. At 60 and 30 days before credit expiry check student renewal. If unrenewed, export and verify encrypted originals, manifests, receipts and SQL. Restore into isolated local PostgreSQL with the compatible reader and test a verified local copy. Revoke temporary grants and tokens. Only after separate cleanup approval remove staging resources, assignments and custom role definitions, and confirm billing ceased. Keep spending protection enabled and never enable automatic conversion.

## Verification on 17 and 18 December

Run from `backend/` with cached models, local tokenizer cache, a disposable pgvector URL and loopback Azurite as above. See the [retrieval protocol](phase-2.md) and [graph replay](phase-3.md).

```sh
python -m pip check
python -m pytest -q -m fast
python -m pytest -q -m "storage or jobs"
python -m pytest -q -m postgres
python -m pytest -q -m retrieval
python -m pytest -q
python -m app.eval.windows
python -m app.eval.run_eval --suite historical --offline
python -m app.eval.run_eval --suite hybrid --offline
python -m app.eval.parity --offline
```

| Check | Local result |
| --- | --- |
| Backend | Phase 4 baseline 110 passed. Final **137 passed, zero failures or skips** in 108.71 s. 1,091 warnings. Storage or jobs 27 passed in 67.35 s. PostgreSQL 29, retrieval 11, fast 87. Marker counts overlap. Dependency check passed. |
| Fast launches | Ten Windows launches including process startup during the build gave linear p95 26.16 s. After build, ten launches took 14.47 to 19.54 s, p95 **19.49 s**. Phase 4 measured 16.96 s. Hosted p95 still unknown. |
| Frontend | From `frontend/` run `npm run lint`, `npx tsc --noEmit`, `npm test`, `npm run build` and `npm run test:e2e`. All passed, nine unit tests and two Chromium flows. Local fixtures only. |
| Retrieval | 71 tokenizer windows passed. Every file rank matched the frozen 86-question, 18-file results. Historical reranked 120 and 220 hit/MRR were .988/.959 and .977/.917. SQL had 86/86 candidates, 84/86 hit@3, .917 MRR@3 and 86/86 hit@5. IDs 12 and 46 missed top three. |
| Streaming | Seed 438 produced 86/86 matching direct/graph v1 pairs with real local retrieval and mocked Groq. Zero extra planner calls. Direct/graph warm first-content p95 4.03/3.90 s and completion 4.54/4.40 s on a busy host. First pair 4.00/3.30 s to first token and 4.50/3.74 s to completion. Human grounding and live performance remain open. |
| Publication | 100 forced PostgreSQL ingestion interleavings, 20 each for stolen claim, expiry, generation change, owner mismatch and duplicate execution. Exactly 20 authorized publications, zero stale or duplicate writes. Separate 100 chat publication interleavings passed. |
| Faults and isolation | Actual subprocess exits before and after SQL commit, API exit before dispatch, lost ACK, receipt rotation and loss, duplicate, malformed message, lease theft, deletion during work, changed owner, cross-tenant refusal, transient SQL/storage failures, exhausted attempts, corrupt originals and cleanup retry passed. A new test caught repeated dispatch after authority changed. Repair now quarantines it. |
| Migration and restore | Interrupted synthetic copy resumed and verified 2,338 bytes with a separate missing exception and unchanged chunk count. Twelve-row inventory paged 10 + 2 with eight eligible and four explicit snippet-only rows. PostgreSQL/Azurite generation change, fallback and preview tests passed. Encrypted SQLite snapshots restored before deletion had current document, course and account receipts replayed twice without resurrection. Managed restore is pending. |
| Infrastructure | `az bicep build --file infra/azure/main.bicep` passed with Bicep 0.50.24.23643. Staging parameters compiled with dummy inputs. Compose emulator profile validated. No ARM what-if, deployment or subscription lookup. |

Ignored local evidence includes `backend/historical-v1-b8df758b-203254.json`, `backend/hybrid-v1-6c5c3967-203622.json` and `backend/.venv/` logs named check-all, check-jobs, final-pg, final-rag, fast-final, par, final-waves, waves-old, cold, load and scan. These are developer diagnostics. No stored release benchmark was replaced.

### Linux resource measurements

The API image uses a digest-pinned Python 3.11 slim base, hashed Linux x86-64 wheels, CPU Torch, OCR libraries, pinned model revisions and an offline tokenizer. [Model hashes](../backend/model-sha256.txt) are checked during the build. Matching cached public artifacts were available. The normal Docker build succeeded after resuming dependency downloads. A fully uncached hosted pull remains to be measured. UID 10001, one Uvicorn process, one model forward at a time, two Torch intra-op threads, one inter-op thread and 25 s graceful shutdown. Two active requests, four waiting for up to two seconds, then 429 with Retry-After. API warmup is optional locally and enabled in staging. Job imports left Torch unloaded. Only ingestion needed the embedding model.

| Image | Docker content size | Disk usage |
| --- | ---: | ---: |
| Phase 4 API | 760 MB | 3.38 GB |
| Phase 5 API including worker and repair | 922 MB | 3.77 GB |
| Frontend | 253 MB | 1.16 GB |

Final image offline startup with warm models and three HTTP 200 probes took 12.35 s. Separate final-image Linux processes shared only a disposable PostgreSQL and Azurite network namespace. The submission intentionally omitted sending. Repair took 10.98 s wall and 97 MB current memory. The worker took 12.10 s wall including 7.78 s indexing a 2,338-byte PDF. Job age at claim was 14.13 s. Worker current memory was 464 MB. Preview succeeded. Account purge followed by 8.87 s of repair left zero Blob bytes, users or documents. The smoke helper requires an empty database named `sm_stage_local` at 127.0.0.1:5432, a fresh loopback emulator, Azure adapters in emulator mode and read-only tests mounted at `/app/tests`. Run `python tests/container_smoke.py init`, then `submit`, the repair and worker entry points, `check`, repair again and `deleted` in separate processes.

For Linux diagnostics mount `backend/tests` at `/app/tests` and `backend/app/eval` at `/app/app/eval`, both read-only. Set `PYTHONPATH=/app`. Use `--network none --cpus=2 --memory=4g --tmpfs /tmp:size=512m`. Run `python tests/load_local.py 100 0 --waves` with warm models. The harness uses ASGI TestClient, real cached retrieval, synthetic SQLite, a mocked provider stream and quota stubs. First-token timing is taken at the ASGI send boundary. Wall times below exclude refused attempts and their retry delay.

| Clients | Successful turns | 429 attempts | Other errors | First token p95 | Completion p95 | Phase 4 completion p95 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 100 | 0 | 0 | 0.226 s | 0.306 s | 0.297 s |
| 2 | 100 | 0 | 0 | 0.519 s | 0.691 s | 0.851 s |
| 4 | 100 | 0 | 0 | 1.123 s | 1.272 s | 1.557 s |
| 8 | 100 | 32 | 0 | 1.620 s | 1.825 s | 2.798 s |

The final run took 132.27 s with 220.63 CPU-seconds, 0.64 s throttled and 679 MB peak. Phase 4 had no refusals. Host load varied and admission now changes the accepted population. Overlapping preview and re-ingestion returned 200 each. Do not infer eight sustained concurrent streams.

The longer diagnostics used a cached Phase 4 base plus Phase 5 SDKs, models and source mounts with the same CPU, memory and scratch caps. They measure local behavior separately from the final-image run.

- Twenty fresh containers with `WARM_MODELS=true` and `python tests/load_local.py 0 0 --cold` gave p50/p95 boot 11.75/16.59 s, first completion including fixture indexing 14.82/20.99 s from script launch, total Docker wall 17.60/25.00 s. No remote pulls or real scale-to-zero transition.
- `python tests/load_local.py 100 1800` used unpaced bursts followed by a 30-minute soak with a three-second pause and periodic preview. At 1/2/4/8 clients, 100/100/82/2 of 100 requests succeeded with 0/0/18/98 refusals and no other errors. Accepted p95 was 0.683/1.227/4.831/7.401 s. Two observations at eight are insufficient for a stable estimate. The soak completed 472 turns without errors. Peak including bursts was 1,440,305,152 bytes (33.5%), ending at 1,222,520,832. Across 1,986.57 s wall, CPU totaled 953.65 s with 8.65 s throttled.
- `python tests/load_scan.py` ran real OCR. A 20 MP PNG took 26.00 s including 1.88 s preview. A padded 25 MiB PDF with 200 repeated scanned pages exceeded the original 240 s decoder limit and published nothing. With the 600 s limit it finished in 450.38 s including 2.07 s preview. Exactly 100 pages indexed and 100 were reported skipped. Across both inputs CPU totaled 862.96 s with 18.67 s throttled. Peak 1,481,379,840 bytes (34.5%). No observed OOM. The repeated-page fixture does not cover all adversarial documents.

## Staging gates

1. Verify hosted Actions for the pushed SHA, required checks, dependency provenance and license review. The GitHub connector returned 404 under both repository names. Identify the correct account and [student offer](https://azure.microsoft.com/en-us/free/students/), remaining balance, expiry, spending protection, shared grants, provider registrations, region policy, [Consumption quota](https://learn.microsoft.com/en-us/azure/container-apps/quotas) for at least 4.25 concurrent cores plus rollout headroom, custom role rights and budget support. Verify actual Neon, registry, Vercel and provider plans. Public prices cannot establish any of these.
2. Present those facts with the re-priced window, stop time, test plan and exact resource list. Obtain explicit cloud authorization before any changes, publishing or billable testing. Keep inference separately gated. With permission run ARM validation and what-if, inspect changes, then provision only the approved synthetic group. Confirm alert delivery, telemetry redaction and emergency stop capability first.
3. Test identity allow/deny behavior, anonymous access denial, secret rotation, TLS, browser origin and SSE through ingress. Measure cold and warm Neon reads/writes, three-query latency, connection waits, CPU, transfer, queue poll cost and six-hour wake impact. Verify single and duplicate deliveries, independent renewal through slow OCR, missed notifications, deliberate termination, timed retry, stale work, cleanup within 24 hours and actual event scale-in.
4. Repeat 20 true zero-to-one starts including pull, at least 100 warm turns at each of 1/2/4/8 clients, the maximum scan, overlapping preview, restart and 30-minute soak. Use synthetic provider responses. Separate any later approved live canary. Record p95 cold first content at most 90 s, warm simple first content at most 5 s and within 20% of control, simple completion at most 20 s and complex at most 60 s. Include refusals and retries. Require zero OOM, steady peak below 75% and worst below 85%.
5. Restore matching synthetic SQL and private objects, replay receipts, reconcile every manifest row and confirm preview, retry and tenant denial. Demonstrate rollback, operator suspension and scale to zero. Reconcile actual spend and confirm cleanup. Keep the independent human quality, authentication and graph gates from previous phases. **Phase 5 remains open and Phase 6 remains on hold.**
