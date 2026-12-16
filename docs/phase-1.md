# StudyMate Phase 1

## What changed

| Area | Before | New behavior |
| --- | --- | --- |
| Generation | The catalog could select retired Llama IDs. | Groq GPT-OSS 20B is the default. The picker also offers 120B. Invalid requests fail, old preferences fall back and rate limits surface to users. |
| Verification | Missing fields, conflicting fields and an explicit failure without claims could all produce a pass. | Only a valid verdict can pass. New revisions get one separate check. Legacy revisions show neutral status. |
| Access | A sample signing key could start the server. A Google callback could hand a bearer to the URL. | Startup validates the signing key, lifetime and OAuth origins. A five-minute state record, provider PKCE, browser cookie and verifier bind the handoff. A single-use code expires after 60 seconds. |
| Documents | File, status and vector changes could commit separately. Duplicate retries could overlap. | Upload commits bytes and job together. A generation and an expiring claim guard publication. Chunk changes roll back with the status. SQL cleanup includes quiz attempts. Disk cleanup retries separately. |
| Chat | Partial responses could replace saved answers. | A completed stream must still own the same course, session and conversation turn. Regeneration names the target message. The client requires a matching terminal event. |

## Reproduce locally

Use Python 3.12 and Node 22.13 or newer. From `backend/` in a fresh virtual environment run `python -m pip install -r requirements-test.txt`, then `python -m pytest -q -m fast`. Fixtures disable dotenv, use temporary SQLite databases and mock inference. The full application uses `requirements.txt` instead.

For PostgreSQL, start a disposable local database from `backend/` in PowerShell.

```powershell
docker run --rm --name studymate-test -d -p 127.0.0.1:55432:5432 -e POSTGRES_DB=studymate_test -e POSTGRES_PASSWORD=offline-test-only pgvector/pgvector:pg16
$env:STUDYMATE_TEST_POSTGRES_URL = "postgresql://postgres:offline-test-only@127.0.0.1:55432/studymate_test"
docker exec studymate-test pg_isready -U postgres
python -m pytest -q -m postgres
docker stop studymate-test
```

Wait for the readiness check to succeed before pytest. The fixture creates the vector extension and an isolated random schema. It drops only that schema. Never point this at a shared database.

From `frontend/` run `npm ci`, `npm run lint`, `npx tsc --noEmit`, `npm test` and `npm run build`. The build downloads Google fonts. CI also builds both Docker images. No model key or Azure subscription is needed for these checks.

## Coordinated release

1. Keep the old and new apps separate during staging. The OAuth handoff, chat metadata and page preview POST change together. Pushing main can deploy the frontend. Keep production on one replica for the initial rollout.
2. Back up the database and practice restoration. Stop writers. Review the first Alembic revision and run `python -m alembic upgrade head` from `backend/` against a staging copy. Startup also upgrades automatically. Allow time for table locks and HNSW/GIN indexes. Resolve any duplicate chunks, orphaned files, mismatched course references and null chunk keys before proceeding. Conflicting data is never silently purged.
3. Generate a fresh signing key, remove the old week-long token setting, and list exact origins in `CORS_ORIGINS`. Configure `FRONTEND_URL` as a bare origin and register the exact backend `/auth/google/callback` URI with Google. Use HTTPS outside local development. Strip query strings from proxy logs and trust forwarded headers only from known ingress addresses. Container access logs are disabled.
4. Plan for reauthentication. Tokens live only in page memory, default to 30 minutes and expire on refresh. Logout and password changes revoke all sessions for the account. Existing accounts without a Google subject cannot sign in through Google until ownership has been independently verified and the correct subject linked. Keep Google sign-in disabled if legacy user migration is unresolved. Never infer the subject from an email match alone.
5. Use an authorized free-tier canary for both model IDs, JSON mode, stream completion and quota errors before enabling generation. Unit tests do not establish live model availability. Release the frontend and API together. Check a fresh login, one PDF upload, citation preview, retry, blocked cross-account access and regeneration.
6. Monitor failures and queue age. Recovery scans up to ten pending or expired jobs every 30 seconds. A claim lasts 15 minutes. After three worker attempts a job requires manual retry. A failed re-index retains prior searchable chunks. Uploaded bytes stay in SQL. The decoder subprocess has a deadline and page, text and pixel caps. Apply memory and request limits at the container and ingress too.

## Rollback

Before deployment, leave the feature branch unmerged to retain the current application. After deployment, stop workers and writes, disable affected sign-in or generation paths, and roll back both applications to a compatible build with signing-key checks intact. Retain the new schema where compatible. The added foreign keys and uniqueness rules can reject old write ordering. For an incompatible rollback restore the verified pre-upgrade snapshot to a separate database, reconcile subsequent writes and switch only after validation. The revision intentionally refuses a destructive downgrade.
