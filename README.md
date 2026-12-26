# StudyMate: AI Study Companion

StudyMate answers questions **only from a student's own course material**. Upload lecture notes and past exam papers, then ask. Each answer cites the exact source page, links related past exam questions, and says *"not found"* instead of guessing.

**[Live app](https://www.studymate.net.in)** · **[Benchmark](https://www.studymate.net.in/benchmark)** · [Architecture](docs/architecture.md) · [Deployment](docs/deployment.md) · [Evaluation](docs/evaluation.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/chat-dark.png">
  <img src="docs/images/chat-light.png" alt="StudyMate answering why Dijkstra's algorithm fails with negative edge weights. The answer cites the lecture notes with [S2] and [S3] tags, carries a 'Verified against your sources' badge, lists its five sources and links a matching question from a past exam paper.">
</picture>

<sub>A real answer from GPT-OSS 20B, with the app running locally. The lecture notes and the exam paper are short samples written for this screenshot.</sub>

The retrieval pipeline is plain Python, with no LangChain or LlamaIndex. Chunking, hybrid search, reranking and verification are each explicit, measured, and can be switched off for comparison.

## Results at a glance

Measured on [QASPER](https://huggingface.co/datasets/allenai/qasper), expert-answered questions about 416 NLP research papers. Each paper was uploaded through the real pipeline, and every question was sent through the live chat endpoint with production settings ([full method](docs/evaluation.md)).

| Measure | Result |
| --- | --- |
| Evidence in the top five sources (Hit@5), 1,309 questions | **.717** in production. **.794** with the rerank score floor off. |
| Answers, one random question from each of the 416 papers | **214** correct, 50 partly correct, 33 wrong, of 297 answered |
| Answerable questions with no answer | 83 of 350 (24 %), the main loss |
| Time to a checked answer | **4.6 s** median, 9.4 s at the 95th percentile |
| First request after the API scales to zero | 9.8 s, measured |

## Highlights

- **Grounded, cited answers.** Answers stream over server-sent events (SSE) with `[S1]`-style citations. Each one opens the source PDF page with the passage highlighted. When the material has no answer, StudyMate gives a fixed "not found" reply.
- **Hybrid retrieval.** pgvector cosine search and PostgreSQL full-text search are fused with reciprocal rank fusion (RRF) and reranked by a cross-encoder. On QASPER, the evaluation found that the reranker's score floor costs 7.6 points of Hit@5 on scientific text. Retuning or removing it is the next fix ([Evaluation](#evaluation)).
- **A budgeted agent loop.** Each turn is a sequence of explicit steps:
  1. route the question;
  2. search;
  3. rewrite the query once if nothing relevant turns up;
  4. draft;
  5. check the draft against its sources;
  6. revise once if the check fails.

  Every turn runs under hard limits on steps, model calls, tokens and time. An answer that still fails its check is withheld, with the reason shown. The path between steps is fixed in code, so text inside an uploaded PDF cannot steer a run ([Agentic chat](#agentic-chat)).
- **OCR ingestion.** Scanned pages and photos of notes are rendered with PyMuPDF and read with RapidOCR.
- **Study tools.** Practice questions, scored quizzes, day-by-day study plans, topic rankings, and insights mined from past exam papers. Each generated item is checked against the notes it cites.
- **Bring your own key.** Users can move from the shared free tier to their own Groq or Gemini key and choose two models: a strong one writes answers, a fast one rewrites searches and checks answers. Keys are sealed with AES-GCM, bound to their owner, verified with the provider before saving and never shown again ([Your own API key](#your-own-api-key)).
- **Production engineering.** It includes:
  - durable, queued indexing with fenced job leases and automatic repair;
  - exactly-once publication of each answer;
  - quotas enforced in SQL;
  - short-lived JWTs and PKCE Google sign-in;
  - least-privilege database roles;
  - Bicep infrastructure as code and CI on every push.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/source-dark.png">
  <img src="docs/images/source-light.png" alt="The source drawer for citation S3: page 1 of the lecture notes PDF with the cited passage highlighted, and the cited snippet quoted below.">
</picture>

<sub>Clicking a citation opens the PDF page it came from, highlights the passage and quotes it below.</sub>

## Architecture

```mermaid
flowchart LR
    B[Browser] -->|HTTPS + SSE| F[Next.js 16<br/>Vercel]
    B -->|REST + SSE| A[FastAPI<br/>Azure Container Apps]
    A -->|enqueue| Q[(Storage Queue)]
    Q --> W[Indexing worker<br/>Container Apps job]
    A --> P[(Neon PostgreSQL<br/>+ pgvector)]
    W --> P
    A --> O[(Azure Blob<br/>originals)]
    A -->|generate| G[Groq free tier<br/>or the user's own<br/>Groq / Gemini key]
```

```mermaid
flowchart LR
    Q[Question] --> R{Router}
    R -->|study question| H[Hybrid search<br/>dense + keyword, RRF]
    H --> RR[Cross-encoder<br/>rerank]
    RR --> GP[Grounded prompt]
    GP --> S[Stream answer]
    S --> V[Verify claims<br/>vs sources]
    R -->|small talk| S
```

| Part | Role |
| --- | --- |
| Frontend | Next.js on Vercel. Chat, citation drawer, documents, study dialogs and the public benchmark page. |
| API | FastAPI on Azure Container Apps. Sign-in, quotas, uploads, retrieval, generation, verification and streaming. It scales to zero when idle. |
| Indexing worker | A Container Apps job woken by the queue. It parses, chunks, embeds and indexes uploads. |
| Repair job | Runs every six hours. It resends missed notifications, recovers stalled jobs and finishes pending deletions. |
| PostgreSQL | Neon with pgvector. It is the system of record, including vectors, the job outbox and the chat run ledger. |

[docs/architecture.md](docs/architecture.md) covers ingestion, the chat pipeline, the streaming contract, storage modes, security and limits.

## Agentic chat

An **agent controller** runs every chat turn, not a single prompt. It moves through explicit steps, and each step picks the next from what it observed:

- whether the question needs retrieval;
- whether search found evidence above the rerank floor;
- whether the draft passes its check.

The steps live in [`backend/app/agent/nodes.py`](backend/app/agent/nodes.py).

```mermaid
flowchart TD
    Q([Question]) --> RT{route}
    RT -->|small talk| TK[talk<br/>answer from history]
    RT -->|too vague| CL[safe<br/>ask which topic]
    CL --> DN
    RT -->|follow-up| RW[rewrite<br/>resolve references]
    RT -->|study question| SR[search<br/>hybrid + rerank]
    RW --> SR
    SR --> GR{grade<br/>evidence found?}
    GR -->|no, first time| RW2[rewrite<br/>broaden query] --> SR
    GR -->|no, already retried| SF[safe<br/>honest 'not found']
    GR -->|yes| DR[draft<br/>stream grounded answer]
    DR --> VA{validate<br/>citations well-formed?}
    VA -->|no| RV
    VA -->|yes| VF{verify<br/>claims vs sources}
    VF -->|fail| RV[revise<br/>one bounded rewrite] --> VA
    VF -->|fail after revision| SF
    VF -->|pass| EX[exam<br/>link past questions]
    EX --> DN([done: answer, citations,<br/>trust badge])
    TK --> DN
    SF --> DN
```

**Budgets on every turn**

| Budget | Per turn |
| --- | ---: |
| Agent steps / nodes | 16 / 18 |
| Searches / tool calls | 3 / 7 |
| Model calls | 5 |
| Total tokens (ceiling) | 16,000 |
| Wall-clock time | 50 s |

The token ceiling covers a draft, a check, one revision and a recheck over five full sources. Each call reserves its upper bound and settles to actual use afterwards. On QASPER, a checked answer used a median of about 3,400 tokens, and 9 in 10 used under 4,000.

**Guardrails**

- **Bounded self-correction.** At most one query rewrite and one answer revision, so the agent cannot loop or burn quota.
- **Honest failure.**
  - Missing evidence gets a "not found" reply, not a guess.
  - A draft that fails its check again after one revision is withheld, and the chat explains why.
  - A missing or late check shows as "Not verified", never as a pass.
  - An answer cut off by its length cap keeps a visible notice.
- **Code decides the path, not the model.** The router is rules. The model never picks a tool or the next step; its only decision is the answer check's pass or fail. Retrieved text, filenames and earlier messages are treated as data, so a PDF that says "ignore your instructions" has nothing to steer.
- **Exactly-once answers.** A run ledger lets only one writer publish each turn, so retries and second tabs cannot duplicate or overwrite answers.
- **Observable.** Every step streams to the browser as a typed event (`tool_started`, `evidence_ready`, `verifying`, `revision`). The chat shows a live rail (Search, Sources, Write, Check) and labels streamed text as a draft until the check passes.

The controller ([`controller.py`](backend/app/agent/controller.py)) is a plain loop over these steps.

### Tried and removed: a multi-hop planner

A rule-based planner split comparison and multi-part questions into separate searches. It ran as a LangGraph state graph with resumable checkpoints and was tested on 180 held-out synthetic cases:

- It completed 91 of 95 complex tasks, the same as a simpler multi-search loop.
- That is 4.2 points above a static split, short of the 10-point bar set for shipping it ([evaluation](docs/evaluation.md#multi-hop-experiment)).

It was off for every production course and was removed in December 2026. The code remains in the history at `b5d7acf`.

### Your own API key

Free-tier users share one Groq quota of 8,000 tokens a minute, and a checked answer uses about 3,400 of them. Under **Profile → Model provider**, a user can switch to their own Groq or Google Gemini key.

| Step | Model | Why |
| --- | --- | --- |
| Draft and revision, quizzes, practice sets, topic rankings | Strong | What the user reads |
| Follow-up rewrite, query broadening, answer check | Fast | Short, structured and frequent |

On the free tier, the chat's model menu picks the writing model, and GPT-OSS 20B does the rest.

- **No user-supplied URLs.** Providers come from a fixed catalog of HTTPS endpoints, so a key cannot point the server at an internal address. Redirects are refused.
- **Sealed at rest.** Keys are encrypted with AES-GCM under a master key held as a Container Apps secret (`PROVIDER_KEY_SECRETS`). The owner's ID and the provider are bound in as associated data, so a ciphertext copied to another row does not decrypt. A versioned key ring lets the master key rotate without losing saved keys.
- **Checked, then write-only.**
  - Saving lists the provider's models with the key. That spends no generation quota and confirms the chosen models exist.
  - The API returns only the last four characters.
  - Keys never appear in logs, URLs or error messages.
  - Deleting your data or account deletes them.
- **Own quota, same guardrails.** A personal key skips the shared quota but keeps every per-turn budget. A rejected key or a rate limit ends the turn with an error that names the key and where to fix it.

The QASPER numbers are for the free-tier GPT-OSS models, mostly 120B. The Gemini models are wired in but not yet evaluated.

## Tech stack

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS v4, react-markdown + KaTeX |
| Backend | Python, FastAPI, SQLAlchemy 2, Alembic, Pydantic, slowapi |
| Agent | Custom step controller with budgets and verification |
| Retrieval | sentence-transformers (`BAAI/bge-small-en-v1.5`, `cross-encoder/ms-marco-MiniLM-L-6-v2`), pgvector, PostgreSQL full-text search, rank-bm25 |
| Documents | pypdf, PyMuPDF, RapidOCR |
| Generation | Groq (GPT-OSS 20B / 120B), optional OpenRouter free models, or the user's own Groq or Gemini key |
| Data | PostgreSQL + pgvector (Neon), Azure Blob and Queue, SQLite for local development |
| Infrastructure | Docker, Azure Container Apps, Bicep, Vercel, GitHub Actions, GitHub Container Registry |

## Getting started

### Option A: Docker Compose

This starts PostgreSQL with pgvector, the API and the frontend.

```bash
cp .env.example .env            # set SECRET_KEY, optionally GROQ_API_KEY
docker compose up --build
```

The frontend runs at http://localhost:3000 and the API docs at http://localhost:8000/docs. Generate a signing key with `python -c "import secrets; print(secrets.token_hex(32))"`. Without a Groq key, everything except answer generation works.

### Option B: Run locally

**Backend** (Python 3.11+):

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # set SECRET_KEY; use DATABASE_URL=sqlite:///./studymate.db for zero setup
python -m alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

SQLite works for development. Dense search then falls back to an in-memory scan, and keyword search to BM25.

**Frontend** (Node 22.13+):

```bash
cd frontend
npm ci
echo "NEXT_PUBLIC_API_URL=http://localhost:8000" > .env.local
npm run dev
```

For sample data, click **Try a sample course** in the app, or run `python -m tests.make_sample_pdfs` in `backend/` to generate PDFs to upload.

## Configuration

The backend reads environment variables or `backend/.env`. [`backend/.env.example`](backend/.env.example) has the full list.

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL with pgvector, or `sqlite:///./studymate.db` |
| `SECRET_KEY` | JWT signing key (required, at least 32 random bytes) |
| `LLM_PROVIDER` | `groq` (default) or `openrouter` |
| `GROQ_API_KEY` / `GROQ_MODEL` | Groq key and default model (`openai/gpt-oss-20b`) |
| `PROVIDER_KEY_SECRETS` | Master keys (`version:base64`, newest first) that seal users' own API keys. Empty turns the feature off. |
| `PROVIDER_RPM` / `PROVIDER_RPD` / `PROVIDER_TPD` | Deployment-wide provider request and token caps |
| `STORAGE_BACKEND` | `postgres` (default), `local` or `azure` for original files |
| `QUEUE_BACKEND` | `inline` (default) or `azure` for separate worker jobs |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` / `GOOGLE_REDIRECT_URI` | Optional Google sign-in |
| `FRONTEND_URL` / `CORS_ORIGINS` | Sign-in return target and allowed browser origins |
| `MAX_UPLOAD_MB` / `MAX_OCR_PAGES` | Upload size and OCR page limits |

Retrieval settings such as the candidate pool, score floor and diversity threshold are in [`backend/app/config.py`](backend/app/config.py), with the reasoning behind each value.

## Testing

From the repository root:

```bash
pip install -r backend/requirements-test.txt                   # adds pytest
(cd backend && python -m pytest -q -m fast)                    # unit and contract tests
(cd frontend && npm run lint && npx tsc --noEmit && npm test)  # lint, types, unit tests
```

The PostgreSQL, storage, job and end-to-end suites are listed in [docs/evaluation.md](docs/evaluation.md#automated-tests). GitHub Actions runs all of them on every push, together with Bicep compilation and both Docker builds.

## Evaluation

StudyMate is measured on [QASPER](https://huggingface.co/datasets/allenai/qasper). Its questions about NLP papers were answered by experts, who also marked the evidence paragraphs. Each of the 416 test papers is uploaded as its own course through the real pipeline, and the questions go through the live chat endpoint with production settings.

| Retrieval, 1,309 test questions with text evidence | Hit@5 | Recall@5 |
| --- | ---: | ---: |
| **Production: hybrid search + cross-encoder + score floor** | **.717** | **.661** |
| Production without the score floor | .794 | .733 |
| Hybrid search, no rerank | .798 | .744 |
| PostgreSQL full-text search only | .765 | .705 |

| Answers, one random question per test paper (416), GPT-OSS 120B | |
| --- | ---: |
| Graded correct / partly correct / wrong | 214 / 50 / 33 of 297 answers |
| Answerable questions refused | 83 of 350 (24 %) |
| Official answer F1 / evidence F1 | .27 / .35 |
| Median time to a checked answer | 4.6 s |

What the numbers show:

- **The rerank score floor hurts on scientific text.** It cuts the five sources short for 402 of 1,309 questions. Without it, Hit@5 rises by 7.6 points, level with hybrid search alone.
- **Refusals, not wrong answers, are the main loss.** For 37 of the 83 answerable questions that got no answer, the evidence was among the sources shown to the model.
- **Official F1 understates correct answers.** It compares StudyMate's full-sentence answers with short reference spans. For context, the fine-tuned LED baseline reports .336 answer F1 and .394 evidence F1.
- **The grades come from one automated grader** (Qwen 3.8 27B), not yet checked against people. With 416 questions, the grade score is .66, with a 95 % interval of .62–.71 (about ±.04).

A synthetic 86-question set stays as an offline regression check. [docs/evaluation.md](docs/evaluation.md) has the method, the ablations, the limits and the commands to reproduce every number.

## Deployment

| Component | Service |
| --- | --- |
| Frontend | Vercel (auto-deploys `main`) |
| API, indexing worker, repair job | Azure Container Apps, defined in [`infra/azure`](infra/azure) |
| Database | Neon PostgreSQL + pgvector |
| Generation | Groq |

The API scales to zero when idle. The first request after a quiet spell waits for a container to start, measured at 9.8 s. Meanwhile the site shows a "Waking the server" bar with a timer. [docs/deployment.md](docs/deployment.md) covers provisioning, secrets, migrations, Google sign-in, operations, cost and rollback.

## Project structure

```
backend/
  app/
    routers/    HTTP endpoints: auth, courses, documents, chat, quiz, practice, insights
    rag/        loader, chunker, store (pgvector), hybrid (RRF), reranker, retriever,
                generator, verifier, llm, exam analysis, study tools
    agent/      chat turn controller and steps, budgets, tool contracts, study tools
    services/   ingestion, chat run ledger, evidence, purge, sealed provider keys
    storage/    SQL, local and Azure Blob originals
    jobs/       queue worker and dispatch, repair, backfill, restore
    eval/       QASPER and offline benchmark harnesses, labeled dataset, published results
  migrations/   Alembic revisions
  tests/        pytest suites and fixtures
frontend/
  app/          landing, auth, dashboard, course workspace, profile, benchmark
  components/   chat, citations, documents, study dialogs, UI primitives
  lib/          API and SSE client, auth, theme, site links
infra/azure/    Bicep templates and parameter file
docs/           architecture, deployment and evaluation
```

## Limitations and roadmap

- **Evaluation scope.** The QASPER results cover:
  - one paper per course;
  - PDFs printed from clean text;
  - 416 end-to-end questions;
  - one automated grader.

  On these papers, the production score floor drops relevant passages. Retuning it on QASPER's development split is the next fix.
- **The answer check confirms support, not correctness.** It checks that an answer is supported by its sources, not that it answers the question. On QASPER it passed all 33 wrong answers.
- **Shared free tier.** Free-tier generation caps chat at roughly 40–60 conversations a day across all users. A personal key lifts that cap for its owner.
- **Evaluated models.** Only the two Groq GPT-OSS models are evaluated. The Gemini models in the catalog are wired in and unit-tested against recorded request shapes, not benchmarked.
- **Third-party cookie.** Sign-ins survive a reload through an HttpOnly refresh cookie set by the API. While the API runs on its Azure address, a different site from the frontend, that cookie is a third-party cookie. Browsers that refuse those, such as Safari, may drop it, and their users sign in again after a reload. Serving the API from a `studymate.net.in` subdomain would make it first-party.
- **Multi-part questions.** A comparison or multi-part question gets one search, so one side can be missing from the sources. A planner for these was tried and removed (see above).

## Author

Built by **Prateek Singh**. [GitHub](https://github.com/PrateekSingh438) · [LinkedIn](https://www.linkedin.com/in/prateek-singh-842577332)
