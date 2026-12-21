# StudyMate — AI Study Companion

Upload your course notes and past exam papers, then ask questions. StudyMate answers **only from your own material**, cites the exact source page, links related past exam questions and says *"not found"* instead of guessing.

**[Live app](https://www.studymate.net.in)** · **[Benchmark](https://www.studymate.net.in/benchmark)** · [Architecture](docs/architecture.md) · [Deployment](docs/deployment.md) · [Evaluation](docs/evaluation.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/chat-dark.png">
  <img src="docs/images/chat-light.png" alt="StudyMate answering why Dijkstra's algorithm fails with negative edge weights. The answer cites the lecture notes with [S2] and [S3] tags, carries a 'Verified against your sources' badge, lists its five sources and links a matching question from a past exam paper.">
</picture>

<sub>A real answer from GPT-OSS 20B, with the app running locally. The lecture notes and the exam paper are short samples written for this screenshot.</sub>

The retrieval pipeline is written in plain Python, with no LangChain or LlamaIndex. Every stage (chunking, hybrid search, reranking and verification) is explicit, measured and can be switched off for comparison.

## Highlights

- **Grounded, cited answers.** Responses stream over SSE with clickable `[S1]` citations that open the highlighted PDF page. When the documents don't contain the answer, StudyMate gives a fixed "not found" reply.
- **Hybrid retrieval, measured on real papers.** pgvector cosine search and PostgreSQL full-text search are fused with reciprocal rank fusion, then reranked by a cross-encoder. QASPER has 1,309 test questions whose expert-marked evidence is text, over 416 NLP papers. On them, hybrid search alone puts the evidence in its top five for **80 %** of questions. Production lowers that to **72 %**, because the cross-encoder's score floor drops relevant passages; without the floor it reaches **79 %**. Tuning or removing the floor is the next fix ([Evaluation](#evaluation)).
- **Measured end to end.** On 121 random QASPER test questions sent through the full agent loop, an automated grader marks **60 of 85 answers** correct and 16 partly correct. The main loss is caution: 24 of 102 answerable questions were refused, 13 of them with the evidence in hand.
- **Budgeted agent loop.** Each turn runs through explicit steps rather than a single prompt. It routes the question, searches, rewrites the query once if nothing relevant turns up, drafts, checks the draft against its sources and revises once if the check fails. All of it stays within strict step, call, token and time budgets. An answer that still fails is withheld, with the reason shown. The path between steps is fixed in code, so text inside an uploaded PDF can't steer a run. See [Agentic chat](#agentic-chat).
- **OCR ingestion.** Scanned papers and photos of notes are rendered with PyMuPDF and read with RapidOCR.
- **Study tools.** Practice questions, scored quizzes, day-by-day study plans, topic rankings and insights mined from past exam papers, all validated against your notes.
- **Bring your own key, with model routing.** Users can switch from the shared free tier to their own Groq or Gemini key and pick two models: a strong one writes and revises answers, a fast one rewrites searches and checks answers. Keys are sealed with AES-GCM, bound to their owner, checked with the provider before saving and never shown again. See [Your own API key](#your-own-api-key).
- **Built for production.** Durable queued indexing with fencing and automatic repair, exactly-once answer publication, SQL-enforced quotas, short-lived JWTs, PKCE Google sign-in, least-privilege database roles and infrastructure as code.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/source-dark.png">
  <img src="docs/images/source-light.png" alt="The source drawer for citation S3: page 1 of the lecture notes PDF with the cited passage highlighted, and the cited snippet quoted below.">
</picture>

<sub>Clicking a citation opens the PDF page it came from, highlights the passage on the page and quotes it below.</sub>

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

Ingestion, the chat pipeline, the streaming contract, storage modes, security and limits are described in [docs/architecture.md](docs/architecture.md).

## Agentic chat

Every chat turn is run by an **agent controller**, not a single prompt. It moves through explicit steps, and each step picks the next one from what it observed. That means whether the question needs retrieval, whether search found evidence above the rerank floor, and whether the draft survives its check. The steps live in [`backend/app/agent/nodes.py`](backend/app/agent/nodes.py).

```mermaid
flowchart TD
    Q([Question]) --> RT{route}
    RT -->|small talk| TK[talk<br/>answer from history]
    RT -->|too vague| CL[safe<br/>ask which topic]
    CL --> DN
    RT -->|comparison or<br/>multi-part| PL[plan<br/>multi-hop, opt-in]
    RT -->|follow-up| RW[rewrite<br/>resolve references]
    RT -->|study question| SR[search<br/>hybrid + rerank]
    RW --> SR
    SR --> GR{grade<br/>evidence found?}
    GR -->|no, first time| RW2[rewrite<br/>broaden query] --> SR
    GR -->|no, already retried| SF[safe<br/>honest 'not found']
    GR -->|yes| DR[draft<br/>stream grounded answer]
    PL -.->|facet searches,<br/>see below| DR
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

**Guardrails on every turn**

| Budget | Simple question | Complex question |
| --- | ---: | ---: |
| Agent steps / nodes | 16 / 18 | 24 / 30 |
| Searches / tool calls | 3 / 7 | 5 / 12 |
| Model calls | 5 | 7 |
| Total tokens (ceiling) | 16,000 | 20,000 |
| Wall-clock time | 50 s | 75 s |

Token ceilings cover a draft, a check, one revision and a recheck over five full sources. Reservations settle to actual use. On QASPER a checked answer used a median of about 3,400 tokens, and 9 in 10 used under 4,000.

- **Bounded self-correction.** At most one query rewrite and one answer revision, so the agent can't loop or burn quota.
- **Honest failure.** If evidence is missing, the agent says so instead of guessing. If a draft still fails its check after one revision, it is withheld and the chat explains why. A missing or late check is shown as "Not verified", never as a pass. An answer cut off by its length cap keeps a visible notice.
- **Code decides the path, not the model.** The router and the planner are rules, and the model never picks a tool or the next step. The only branch a model decides is the answer check's pass or fail. Retrieved text, filenames and earlier messages are treated as data, so a PDF that says "ignore your instructions" has nothing to steer.
- **Exactly-once answers.** A run ledger lets only one writer publish each turn, so retries and second tabs can't duplicate or overwrite answers.
- **Observable.** Every step streams to the browser as a typed event (`tool_started`, `evidence_ready`, `verifying`, `revision`). The chat shows them as a live rail (Search, Sources, Write, Check) and labels the streamed text a draft until the check passes.

### Multi-hop planner (LangGraph, opt-in)

By default the controller is a plain loop over the steps above. A course with the multi-hop flags switched on runs the same steps as a **LangGraph** state graph ([`graph.py`](backend/app/agent/graph.py)), which adds a planner and resumable checkpoints. For comparison and multi-part questions, a rule-based planner ([`facets.py`](backend/app/agent/facets.py)) splits the question into 1–3 tasks, runs a search for each facet (a dependent search can use a term discovered by an earlier one) and merges the evidence before drafting.

```mermaid
flowchart LR
    Q([Compare A and B]) --> PL[plan<br/>split into facets]
    PL --> F1[search facet A]
    PL --> F2[search facet B]
    F1 --> MG{merge<br/>every facet covered?}
    F2 --> MG
    MG -->|missing facet| RF[shared reformulation<br/>search again] --> MG
    MG -->|conflicting sources| VA[validate]
    MG -->|covered| DR[draft<br/>max 8 evidence chunks]
    DR --> VA --> VF[verify]
    CK[(encrypted checkpoint<br/>after every step)] -.-> PL
    CK -.-> MG
```

In this mode an interrupted run can resume for 15 minutes from an encrypted checkpoint saved after every step. The planner is **off by default**: in a seeded evaluation on 180 held-out synthetic cases it completed 91/95 complex tasks, 4.2 points better than a static split but tied with a simpler multi-search method, so it didn't clear the bar for promotion ([evaluation](docs/evaluation.md#multi-hop-experiment)). Enable it per course with the `graph_enabled` and `multi_hop` flags.

### Your own API key

Everyone on the free tier shares one Groq quota of 8,000 tokens a minute, and a checked answer uses about 3,400 of them. In **Profile → Model provider**, a user can switch to their own Groq or Google Gemini key instead.

| Step | Model | Why |
| --- | --- | --- |
| Draft and revision, quizzes, practice sets, topic rankings | Strong | What the user reads |
| Follow-up rewrite, query broadening, answer check | Fast | Short, structured and frequent |

On the free tier the chat's model menu picks the writing model and GPT-OSS 20B does the rest, as before.

- **No user-supplied URLs.** Providers come from a fixed catalog with fixed HTTPS endpoints, so a key cannot point the server at an internal address. Redirects are refused.
- **Sealed at rest.** Keys are encrypted with AES-GCM under a master key held as a Container Apps secret (`PROVIDER_KEY_SECRETS`). The owner's ID and the provider are bound in as associated data, so a ciphertext copied to another row will not decrypt. A versioned key ring allows the master key to be rotated without losing saved keys.
- **Checked, then write-only.** Saving lists the provider's models with the key, which spends no generation quota and confirms the chosen models exist. The API returns only the last four characters. Keys never appear in logs, URLs or error messages, and deleting your data or account deletes them.
- **Own quota, same guardrails.** Requests on a personal key skip the shared quota but keep every per-turn step, call, token and time budget. A rejected key or a rate limit ends the turn with an error that names the key and where to fix it.

The QASPER numbers are for the free-tier GPT-OSS models, mostly 120B. The Gemini models are wired in but have not been evaluated.

## Tech stack

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS v4, react-markdown + KaTeX |
| Backend | Python, FastAPI, SQLAlchemy 2, Alembic, Pydantic, slowapi |
| Agent | Custom step controller with budgets and verification. LangGraph with encrypted checkpoints for the opt-in multi-hop planner. |
| Retrieval | sentence-transformers (`BAAI/bge-small-en-v1.5`, `cross-encoder/ms-marco-MiniLM-L-6-v2`), pgvector, PostgreSQL full-text search, rank-bm25 |
| Documents | pypdf, PyMuPDF, RapidOCR |
| Generation | Groq (GPT-OSS 20B / 120B), optional OpenRouter free models, or the user's own Groq or Gemini key |
| Data | PostgreSQL + pgvector (Neon), Azure Blob and Queue, SQLite for local development |
| Infrastructure | Docker, Azure Container Apps, Bicep, Vercel, GitHub Actions, GitHub Container Registry |

## Getting started

### Option A: Docker Compose

Starts PostgreSQL with pgvector, the API and the frontend.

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

SQLite works for development. Dense search then falls back to an in-memory scan and keyword search to BM25.

**Frontend** (Node 22.13+):

```bash
cd frontend
npm ci
echo "NEXT_PUBLIC_API_URL=http://localhost:8000" > .env.local
npm run dev
```

For sample data, click **Try a sample course** in the app, or run `python -m tests.make_sample_pdfs` in `backend/` to generate PDFs to upload.

## Configuration

The backend reads environment variables or `backend/.env`. See [`backend/.env.example`](backend/.env.example) for the full list.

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

PostgreSQL, storage, job and end-to-end suites are listed in [docs/evaluation.md](docs/evaluation.md#automated-tests). GitHub Actions runs all of them on every push, together with Bicep compilation and both Docker builds.

## Evaluation

StudyMate is measured on [QASPER](https://huggingface.co/datasets/allenai/qasper), whose questions about NLP papers were answered by experts who marked the evidence paragraphs. Each of the 416 test papers is uploaded as its own course through the real pipeline, and questions go through the live chat endpoint with production settings.

| Retrieval, 1,309 test questions with text evidence | Hit@5 | Recall@5 |
| --- | ---: | ---: |
| **Production: hybrid search + cross-encoder + score floor** | **.717** | **.661** |
| Production without the score floor | .794 | .733 |
| Hybrid search, no rerank | .798 | .744 |
| PostgreSQL full-text search only | .765 | .705 |

| Answers, 121 random test questions, GPT-OSS 120B | |
| --- | ---: |
| Graded correct / partly correct / wrong | 60 / 16 / 9 of 85 answers |
| Answerable questions refused | 24 of 102 (24 %) |
| Official answer F1 / evidence F1 | .28 / .35 |
| Median time to a checked answer | 3.9 s |

- The rerank score floor hurts on scientific text. It cuts the five sources short for 402 of 1,309 questions; without it, Hit@5 rises by 7.6 points, level with hybrid search alone.
- Refusals, not wrong answers, are the main loss. For 13 of the 24 refused answerable questions the evidence was among the sources shown to the model.
- Official F1 compares StudyMate's sentence answers with short reference spans, so it understates correct answers. The fine-tuned LED baseline reports 33.63 answer F1 and 39.37 evidence F1.
- Grades come from one automated grader (Qwen 3.8 27B), not yet checked against people. 121 questions give wide intervals (grade score .66, 95 % interval .59–.74).

A synthetic 86-question set stays as an offline regression check. Methodology, the ablations, limits and the commands to reproduce are in [docs/evaluation.md](docs/evaluation.md).

## Deployment

| Component | Service |
| --- | --- |
| Frontend | Vercel (auto-deploys `main`) |
| API, indexing worker, repair job | Azure Container Apps, defined in [`infra/azure`](infra/azure) |
| Database | Neon PostgreSQL + pgvector |
| Generation | Groq |

The API scales to zero when idle. The first request after a quiet spell waits for a container to start, measured at 9.8 s, and the site shows a "Waking the server" bar with a timer meanwhile. [docs/deployment.md](docs/deployment.md) covers provisioning, secrets, migrations, Google sign-in, operations, cost and rollback.

## Project structure

```
backend/
  app/
    routers/    HTTP endpoints: auth, courses, documents, chat, quiz, practice, insights
    rag/        loader, chunker, store (pgvector), hybrid (RRF), reranker, retriever,
                generator, verifier, llm, exam analysis, study tools
    agent/      chat turn controller, budgets, checkpoints, optional multi-hop graph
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

- QASPER results cover one paper per course, PDFs printed from clean text, 121 end-to-end questions and one automated grader. The production score floor drops relevant passages on these papers.
- The answer check confirms that an answer is supported by its sources, not that it answers the question. On QASPER it passed all 9 wrong answers.
- Free-tier generation caps chat at roughly 40–60 conversations a day across all users. A user's own key lifts that cap for them.
- Only the two Groq GPT-OSS models have been evaluated. The Gemini models in the catalog are wired in and unit-tested against recorded request shapes, not benchmarked.
- Sessions live in page memory, so a full refresh requires signing in again. HttpOnly-cookie refresh tokens are planned.
- The multi-hop planner stays off until it beats simpler controls on independently graded coursework.
