# Architecture

StudyMate is a Next.js frontend and a FastAPI backend. The backend owns retrieval, generation, verification and all persistent state. This page describes how the pieces fit together, what each stage guarantees, and the limits it enforces.

## Design principles

- **Grounded or silent.** An answer is built only from the student's own sources and must cite them. When the evidence is missing, or the answer fails its check, the user sees "not found" or a withheld answer with the reason, never a guess.
- **Code owns control flow.** The next step of a chat turn is chosen by code from what it observed. Model output, retrieved text and filenames are data, never instructions.
- **Everything is bounded.** Every turn, upload and study request has hard caps on steps, calls, tokens, time, pages, pixels and bytes. Quotas live in SQL, so they hold across processes.
- **SQL is the source of truth.** Job state, retries, quotas and the chat run ledger are database rows, written in transactions. The queue only wakes a worker, and a lost message is recovered from SQL.
- **Fail closed.** A stale worker cannot publish, a changed course invalidates a run, and a corrupted original is refused rather than served.
- **Measured, not assumed.** Each retrieval stage can be switched off and is benchmarked on a public dataset ([evaluation](evaluation.md)).

## Components

```mermaid
flowchart LR
    B[Browser] -->|HTTPS + SSE| F[Next.js 16<br/>Vercel]
    B -->|REST + SSE| A[FastAPI API<br/>Azure Container Apps]
    A -->|enqueue| Q[(Azure Storage Queue)]
    Q -->|KEDA trigger| W[Indexing worker<br/>Container Apps job]
    R[Repair job<br/>every 6 h] --> P
    A --> P[(Neon PostgreSQL<br/>+ pgvector)]
    W --> P
    A --> O[(Azure Blob<br/>originals)]
    W --> O
    A -->|chat completions| G[Groq GPT-OSS 20B / 120B,<br/>or the user's own<br/>Groq / Gemini key]
```

| Component | Responsibility |
| --- | --- |
| Frontend (`frontend/`) | App Router UI, SSE chat client, citation drawer, study dialogs and the public benchmark page. It holds short-lived access tokens in page memory and restores them after a reload from an HttpOnly refresh cookie. |
| API (`backend/app`, role `api`) | Authentication, quotas, uploads, retrieval, generation, verification and streaming. It scales to zero when idle. |
| Worker (`app.jobs.worker`, role `worker`) | Indexes queued documents. One execution drains waiting messages, up to 25 documents or 300 seconds, so later uploads share one cold start. |
| Repair (`app.jobs.reconcile`, role `repair`) | Resends missed notifications, adopts abandoned jobs, expires leases, ends abandoned chat runs and drains due deletions. |
| PostgreSQL | System of record for users, courses, documents, chunks, vectors, conversations, quizzes, the job outbox and the run ledgers. |
| Blob storage | Private originals in Azure mode. The default `postgres` backend keeps originals in SQL instead. |

Each process uses its own database login with least-privilege grants. Hosted processes never run migrations (`AUTO_MIGRATE=false`).

## Ingestion

```mermaid
flowchart LR
    U[Upload<br/>PDF or image] --> V[Validate format<br/>in a child process]
    V --> S[Store original<br/>+ outbox row]
    S --> N[Notify queue<br/>or run inline]
    N --> T{Text layer?}
    T -->|yes| X[pypdf text]
    T -->|no| O[PyMuPDF render<br/>+ RapidOCR]
    X --> C[Sentence-aware chunks<br/>220 words, 40 overlap]
    O --> C
    C --> E[bge-small embeddings<br/>with document prefix]
    E --> P[(Publish chunks, index<br/>and status in one transaction)]
```

1. **Upload.** The API checks file signatures, then parses the file in a child process with a 20-second deadline before reserving space.
   - On Linux the child also runs under memory and file-size limits, so a hostile file cannot exhaust the API.
   - A repeated `Idempotency-Key` returns the same record; changed input under the same key returns 409.
2. **Delivery.** The original, the document row and the outbox row commit together. Only then does the API send an opaque `{job, generation}` notification. Listing documents retries unsent work.
3. **Claims.** A 120-second lease, a random fencing token and a generation number guard each document. A heartbeat renews the lease and the message's queue visibility every 30 seconds. A stale or fenced worker can never publish.
4. **Text and chunks.**
   - Pages with a text layer are read with pypdf. Pages with almost no text are rendered at up to 200 dpi and read with RapidOCR, up to 100 OCR pages a document. Images are read directly, upright from their EXIF rotation.
   - Text is packed sentence by sentence into 220-word chunks with 40 words of overlap, page by page, so every chunk has one page number to cite.
   - Each chunk must fit both the embedding model's 512-token window, prefix included, and the cross-encoder's 512-token pair window. Sentences that are too long are split.
5. **Embeddings.** `BAAI/bge-small-en-v1.5` (384 dimensions) embeds each chunk with a "title, page N." prefix, so a chunk knows its document. The prefix is embedded but not stored as text.
6. **Publication.** Chunks, the active index pointer, OCR coverage and the final status commit in one transaction. The worker acknowledges the message only after the commit, so a lost acknowledgement is consumed safely on redelivery.
7. **Failures.** Transient errors get three attempts, delayed 30 and then 120 seconds. Ownership changes are quarantined. The repair job recovers anything left behind.

`QUEUE_BACKEND=inline` runs the same claim and publication logic inside the API process, which is convenient for local development.

## Chat

A budgeted agent controller runs each turn; the README's [Agentic chat](../README.md#agentic-chat) section diagrams its steps and guardrails. The controller ([`controller.py`](../backend/app/agent/controller.py)) is a plain loop over the steps in [`nodes.py`](../backend/app/agent/nodes.py), and code, never the model, chooses the next step. The flow below shows the retrieval path in more detail.

```mermaid
flowchart TD
    Q[Question] --> RT{Router}
    RT -->|small talk| CV[Answer from history] --> S
    RT -->|study question| RW[Rewrite follow-ups]
    RW --> H[Hybrid search: pgvector cosine<br/>+ full-text, fused with RRF]
    H --> RR[Cross-encoder rerank]
    RR --> FL{Above floor?}
    FL -->|no| RE[One bounded rewrite<br/>and retry] -->|still empty| NF[Not found]
    FL -->|yes| DD[Diversity filter]
    DD --> GP[Grounded prompt<br/>S1..Sk tags]
    GP --> S[Stream tokens]
    S --> VF[Verifier: claims vs sources<br/>at most one revision]
    VF -->|pass| D[Citations, exam links<br/>and trust badge]
    VF -->|still fails| WH[Withheld, with the reason]
```

### Retrieval

1. Dense and keyword search each return up to 40 candidates. Dense search is pgvector cosine distance on the bge-small query embedding. Keyword search is PostgreSQL English full-text search.
2. Reciprocal rank fusion (constant 60) merges the two lists.
3. The `ms-marco-MiniLM-L-6-v2` cross-encoder reranks the pool.
4. Results below a score floor of −8 are dropped, and near-duplicates (Jaccard 0.8) are removed.
5. At most five chunks reach the prompt.

Small courses (up to 1,000 chunks) are scanned exactly; larger ones use the HNSW index and fall back to an exact scan if it returns too few. Each search logs a `rag.trace` line with stage timings and candidate counts. Every chunk is checked against the course's active SQL rows before its text is shown to the model.

### Citations

The prompt asks for one `[S1]`-style tag per factual sentence. Before validation:

- variants the model sometimes writes (`[S1, S2]`, `(S1)`, `【S1†L3】`, `[S1-S3]`) are normalised to canonical tags;
- reworded refusals are mapped to the canonical refusal.

Neither triggers a revision.

### Verification

A separate call to the fast model (GPT-OSS 20B on the free tier) checks the draft's claims against the cited sources. It returns a structured verdict, parsed strictly. It confirms that claims are supported, not that the answer addresses the question.

| Outcome | What the user sees |
| --- | --- |
| A well-formed passing verdict | The answer, with a passing badge |
| A failed check | One revision, then a second check |
| Fails again after the revision | The draft is replaced by the refusal. `verification.withheld` is set with a `reason` (`citations` or `unsupported`), which the chat explains. |
| Unavailable or late | "Not verified", never a pass |

### Length

A draft that reaches its output cap is kept, with a short notice that it was cut off.

### Budgets

Every turn has caps on steps, searches, provider calls, tokens and wall-clock time ([`budgets.py`](../backend/app/agent/budgets.py)).

- Each call reserves its prompt plus its output cap. A streamed draft also holds a measured reservation for its check, so a draft that has been shown can always be checked.
- Reservations settle to actual use.
- A deployment-wide limiter charges provider attempts per minute and per rolling day. New chats are admitted only below 80 % of each cap. The error event carries the server's explanation of which limit was reached.

### Model routing

Each model call names a role.

- With a personal key, `strong` calls (draft, revision, study sets) use the user's strong model, and `fast` calls (rewrite, broadening, verification) use their fast model.
- The profile travels in a context variable that asyncio tasks and `to_thread` workers inherit, so every call in a run sees the same key ([`byok.py`](../backend/app/rag/byok.py)).
- Personal-key calls skip the deployment-wide limiter but keep the per-turn budgets. They are not settled against provider-reported usage, because providers count tokens differently; each call keeps its own estimated reservation instead.

### Durability

Each turn is recorded in a run ledger keyed by a client `request_id`.

- A request ID reused with different content returns 409.
- A unique index allows one active run per conversation.
- Before publishing, the ledger re-checks the session, the run's lease and the course's content version. A run whose sources changed mid-turn cannot publish.
- Only one writer can publish a turn, so a retry or a second tab cannot duplicate or overwrite an answer.

### Stream contract

`POST /chat/{kb_id}` with `stream_version: 2` and a random `request_id` returns server-sent events, one JSON object per event.

- Every event carries `v`, `request_id`, `run_id` and a gap-free `seq`.
- A stream starts with `run_started`, and may then emit `status`, `tool_started`, `tool_completed`, `evidence_ready`, `token`, `verifying` and `revision`.
- It ends with exactly one of `done`, `error` or `cancelled`.
- `done` is sent after the database commit and carries the canonical content, citations, exam links and verification.
- A heartbeat keeps idle connections open.

If the connection drops, read `GET /chat/runs/{run_id}` or `GET /chat/requests/{request_id}` instead of resubmitting. `POST /chat/runs/{run_id}/cancel` stops a run. Runs keep no checkpoint, so after a dropped connection the chat checks the run and offers a retry.

## Study tools

| Tool | Behaviour |
| --- | --- |
| Quizzes | 1–15 multiple-choice questions from the notes on a topic |
| Practice sets | 1–20 questions with answers |
| Study plans | 1–30 days |
| Topic rankings | Recent quiz weakness, past exam questions and notes coverage, weighted 50/30/20 |
| Exam analysis | Recurring question topics found in uploaded exam papers |

Quizzes and practice sets are generated from the course's notes:

- every item, answer key and cited tag is validated against the same passages;
- a set with an unverifiable item fails as a whole.

## Storage modes

| Setting | Behavior |
| --- | --- |
| `STORAGE_BACKEND=postgres` | Default. Originals live in SQL, in the same transaction as the document metadata. |
| `STORAGE_BACKEND=local` | Files under `UPLOAD_DIR/objects`. Back the directory up with the database. |
| `STORAGE_BACKEND=azure` | Private Blob container, accessed with a managed identity. No account keys or public URLs. |
| `READ_PREFERENCE=verified` | Check version, size and SHA-256 on every external read and fail closed on corruption. |

Deleting a document removes its chunks, originals and jobs in one transaction and records a deletion receipt. Because of the receipt, a database restore cannot bring deleted data back (`python -m app.jobs.restore`).

## Security

### Tokens and sessions

- Access tokens are short-lived HS256 JWTs (30 minutes by default), held only in page memory. Startup refuses weak signing keys and insecure OAuth origins.
- A refresh token in an HttpOnly cookie (`Path=/auth`, 14 days, renewed on use) buys new access tokens, so a reload or a new tab stays signed in. It has its own JWT audience, so neither kind of token is accepted in place of the other.
- Signing out or changing the password bumps the user's session version, which revokes every access and refresh token at once. Logout works from the cookie alone, so an expired access token cannot leave a session behind.
- In production the API and the frontend are on different sites, so the cookie is `Secure`, `SameSite=None` and `Partitioned`. Every endpoint that sets or reads it refuses a browser `Origin` outside the CORS list.
- Google sign-in uses PKCE, a five-minute state record, a browser-bound cookie and a single-use 60-second code exchange. No bearer token ever appears in a URL.

### Data isolation and untrusted input

- Every query is scoped to the owner's course in SQL. Quotas are enforced in the database, so they hold across replicas.
- Retrieved text, filenames and earlier messages are treated as untrusted data and cannot choose tools or operations.
- CORS uses an explicit origin list. Wildcards are rejected at startup.

### Users' own API keys

They are sealed with AES-GCM under a versioned master key, with the owner and the provider as associated data ([`provider_keys.py`](../backend/app/services/provider_keys.py)). They are:

- checked with the provider before saving;
- never returned or logged;
- sent only to their provider's fixed HTTPS endpoint.

## Limits

| Limit | Value |
| --- | --- |
| Original file | 25 MiB, 200 pages |
| OCR pages per document | 100 |
| Storage per user / overall | 100 MiB / 3 GB |
| Decoded pixels per page | 20 million |
| Extracted characters | 2 million |
| Supported formats | PDF, JPEG, PNG, WebP |

## Removed features

A LangGraph multi-hop planner with encrypted checkpoints sat behind the per-course `graph_enabled` and `multi_hop` flags. It was off for every production course. In a paired synthetic evaluation it did not beat a simpler multi-search control ([evaluation](evaluation.md#multi-hop-experiment)), so it was removed in December 2026. Its database columns and the empty `graph_checkpoints` table remain until a migration drops them.
