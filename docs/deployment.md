# Deployment and operations

Production runs on free and student tiers: Vercel for the frontend, Azure Container Apps for the API and jobs, Neon for PostgreSQL and Groq for generation. This page covers provisioning, secrets, migrations, operations, cost and rollback.

| Piece | Service | Notes |
| --- | --- | --- |
| Frontend | Vercel, root directory `frontend/` | `main` deploys to production at www.studymate.net.in. Other branches get preview URLs. |
| API | Azure Container Apps, Korea Central | Consumption plan, 2 vCPU / 4 GiB, 0–1 replicas, public HTTPS ingress |
| Indexing worker | Container Apps event job | Triggered by the `ingest` queue, polled every 10 seconds, at most one execution at a time |
| Repair | Container Apps scheduled job | Every six hours |
| Originals and queue | Azure Storage (Blob + Queue) | Private, managed identity only, no shared keys |
| Database | Neon PostgreSQL 18 + pgvector, Singapore | Pooled TLS connections with `verify-full` |
| Images | GitHub Container Registry (private) | Deployed by immutable digest |
| Generation | Groq `openai/gpt-oss-20b` by default, `openai/gpt-oss-120b` selectable in the chat | OpenRouter free models are a supported fallback. Users can add their own Groq or Gemini key. |

> **Region.** Azure for Students allows only a few regions. Korea Central is the closest of them to the Singapore database that offers Container Apps. Groq rejected requests from the East Asia (Hong Kong) region.

## Infrastructure as code

[`infra/azure/main.bicep`](../infra/azure/main.bicep) creates everything in one empty resource group:

- four user-assigned managed identities (`api`, `worker`, `repair`, `scaler`);
- the Container Apps environment;
- the storage account, with least-privilege custom roles;
- the API and both jobs;
- a monthly budget with actual and forecast alerts.

[`staging.bicepparam`](../infra/azure/staging.bicepparam) reads every input from environment variables, so no secret is written to disk.

| Variable | Purpose |
| --- | --- |
| `STAGE_LOCATION` | Azure region, default `koreacentral` |
| `STAGE_IMAGE_DIGEST` | `ghcr.io/<owner>/<repo>@sha256:…` used by the API and both jobs |
| `STAGE_REGISTRY_USER` / `STAGE_REGISTRY_TOKEN` | Read-only package token for the private registry |
| `STAGE_API_DATABASE` / `STAGE_WORKER_DATABASE` / `STAGE_REPAIR_DATABASE` | Pooled connection strings for the three runtime logins |
| `STAGE_SIGNING_KEY` | JWT signing key, at least 32 random bytes |
| `STAGE_GROQ_API_KEY` | Groq key. Takes precedence over OpenRouter. |
| `STAGE_OPENROUTER_API_KEY` | Optional free-tier fallback |
| `STAGE_PROVIDER_KEY_SECRETS` | Optional master keys for users' own API keys, `version:base64(32 bytes)`, newest first. Empty turns the feature off. |
| `STAGE_FRONTEND_ORIGIN` / `STAGE_EXTRA_ORIGINS` | Main frontend origin (the Google sign-in return target) and extra comma-separated CORS origins |
| `STAGE_GOOGLE_CLIENT_ID` / `STAGE_GOOGLE_CLIENT_SECRET` | Optional Google OAuth. The callback is derived from the API's hostname. |
| `STAGE_TESTER_CIDR` | Optional single allowed CIDR. Empty means public ingress. |
| `STAGE_ALERT_EMAIL` / `STAGE_BUDGET_START` | Budget alert recipient and the first day of the current month |

```sh
az group create -n rg-studymate-stage-kr -l koreacentral
az deployment group what-if -g rg-studymate-stage-kr -p infra/azure/staging.bicepparam
az deployment group create  -g rg-studymate-stage-kr -p infra/azure/staging.bicepparam
```

Review the what-if output before every deployment. Redeploying with a new `STAGE_IMAGE_DIGEST` rolls the API, worker and repair job together.

## Database

1. **Create the project.** Create a Neon project with pgvector available. Keep the owner connection for migrations only.
2. **Migrate.** Run migrations once from a trusted machine over a direct connection: `DATABASE_URL=<owner url> python -m alembic upgrade head` from `backend/`. Revisions are additive and take a migration lock.
3. **Create the runtime logins.** Create separate `api`, `worker` and `repair` logins with table- and column-level grants.
   - Workers cannot read password hashes or email addresses.
   - No runtime role can create schema objects or modify `alembic_version`.
4. **Grant new tables before rolling out.** After a migration that adds a table, grant it to the logins that need it before rolling out the image. For example, revision `007_provider_keys` adds `provider_keys`, which only the API login may use: `GRANT SELECT, INSERT, UPDATE, DELETE ON provider_keys TO <api login>`.

The API's `/ready` check waits for the expected revision, so migrate first, then deploy.

## Building and publishing the API image

```sh
docker build -t ghcr.io/<owner>/<repo>:<commit> backend
docker push ghcr.io/<owner>/<repo>:<commit>
```

The image:

- installs hash-pinned Linux dependencies;
- verifies the model files against [`model-sha256.txt`](../backend/model-sha256.txt) and loads them offline;
- runs as UID 10001.

Record the pushed digest and deploy that digest, never a mutable tag.

## Frontend

Set `NEXT_PUBLIC_API_URL` in Vercel to the API's HTTPS origin.

- It must be a **Config** variable, because Vercel rejects Secret variables with a public prefix.
- The value is baked in at build time, so redeploy after changing it.
- To point a single preview branch at a different backend, use a branch-scoped Preview entry.

## Google sign-in

1. In Google Cloud Console, add `https://<api host>/auth/google/callback` to the OAuth client's authorized redirect URIs.
2. Deploy with `STAGE_GOOGLE_CLIENT_ID`, `STAGE_GOOGLE_CLIENT_SECRET` and `STAGE_FRONTEND_ORIGIN` set. The frontend origin must also be an allowed CORS origin, which the template guarantees.

## Operations

| Task | How |
| --- | --- |
| Health | `GET /health` (liveness), `/startup`, `/ready` (database revision check, cached for 5 minutes) |
| Live API logs | `az containerapp logs show -n sm-stage-api -g <rg> --type console` |
| Log history | The environment ships console logs to the `<prefix>-env-logs` Log Analytics workspace (30-day retention, 0.1 GB daily cap), queryable as `ContainerAppConsoleLogs_CL` |
| Worker runs | `az containerapp job execution list -n sm-stage-worker -g <rg>` |
| Immediate repair | Start the repair job, or run `python -m app.jobs.reconcile` with the repair login |
| Retrieval traces | JSON lines on the `rag.trace` logger, with stage timings and candidate counts |
| Answer failures | `Draft failed validation`, `Revision unavailable`, `Answer withheld` and `Chat stage stopped` lines on the agent loggers, with counts and reasons but no message text |

### Capacity

Groq's free tier allows GPT-OSS 20B about 1,000 requests and 200,000 tokens a day.

- `PROVIDER_RPM=24` and `PROVIDER_RPD=800` leave headroom, and new chats are admitted only below 80 % of each cap.
- In practice the token budget allows roughly 40–60 chats a day, shared by all users.
- The binding limit is usually tokens per minute. On QASPER a checked answer used a median of about 3,400 of the 8,000 allowed. Each step reserves its upper bound until it settles, so back-to-back questions can queue for the next minute.

### Cost

Everything scales to zero when idle.

| Item | Cost |
| --- | --- |
| Container Apps, 2 vCPU / 4 GiB | About $0.22 per awake hour, after a monthly free grant of roughly 25 such hours |
| Storage | Cents per month |
| Log ingestion | Capped at 0.1 GB a day, inside the free monthly allowance |

The budget alerts at 50, 80 and 100 % of actual and forecast spend.

### Latency

- **Uploads.** A single upload waits for the queue poll and a worker cold start, about a minute in all. Uploads that arrive together share one cold start.
- **First request.** The first request after the API scales to zero also waits for a cold start, measured at 9.8 s. Meanwhile the frontend shows a "Waking the server" bar with a seconds counter, and says it is slower than usual after 90 s.

### Master key rotation

1. Generate a new 32-byte key and prepend it as the next version: `2:<new>,1:<old>`.
2. New keys are now sealed with version 2, and saved ones still open with version 1.
3. Drop version 1 only after every saved key has been re-entered or re-sealed.

> Replacing the only entry makes every saved key unreadable. The chat then asks users to enter theirs again.

## Rollback

- **Application:** redeploy the previous image digest. All three roles move together.
- **Storage:** set `STORAGE_BACKEND=postgres` and `READ_PREFERENCE=legacy`. Keep Blob access until every external-only original has been copied back.
- **Database:** migrations are additive and have no destructive downgrade.
  1. Restore an encrypted backup into an isolated database.
  2. Run `python -m app.jobs.restore <journal> --isolated-restore` against the copy, so deletions recorded after the backup are applied again.
  3. Reconnect the application.

## Local Azure emulation

The Compose `emulator` profile starts Azurite on loopback for the storage and job tests.

```sh
docker compose --profile emulator up -d azurite
STUDYMATE_TEST_AZURITE=1 python -m pytest -q -m "storage or jobs"
```

To run the queue locally:

1. Set `AZURITE=true`, `STORAGE_BACKEND=azure` and `QUEUE_BACKEND=azure` for the API.
2. In a second terminal, run `python -m app.jobs.worker` with `PROCESS_ROLE=worker`.
