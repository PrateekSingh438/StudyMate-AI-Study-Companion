# StudyMate — AI Study Companion

Upload your course notes and past exam papers, then ask questions. StudyMate answers **only from your own material**, cites the exact source page, links related past exam questions and says *"not found"* instead of guessing.

**[Live app](https://www.studymate.net.in)** · **[Benchmark](https://www.studymate.net.in/benchmark)** · [Architecture](docs/architecture.md) · [Deployment](docs/deployment.md) · [Evaluation](docs/evaluation.md)

The retrieval pipeline is written in plain Python, with no LangChain or LlamaIndex. Every stage (chunking, hybrid search, reranking and verification) is explicit, measured and can be switched off for comparison.

## Highlights

- **Grounded, cited answers.** Responses stream over SSE with clickable `[S1]` citations that open the highlighted PDF page. Questions the documents cannot answer get a deterministic refusal.
- **Hybrid retrieval with reranking.** pgvector cosine search and PostgreSQL full-text search are fused with reciprocal rank fusion, then reranked by a cross-encoder. On the labeled benchmark this lifts MRR@3 from **.73 to .92** at a **.98 hit rate**.
- **Self-checking answers.** A verifier compares every claim with the cited sources and allows one bounded revision. The result appears as a trust badge, and a missing or late check is never shown as a pass.
- **OCR ingestion.** Scanned papers and photos of notes are rendered with PyMuPDF and read with RapidOCR.
- **Study tools.** Practice questions, scored quizzes, day-by-day study plans, topic rankings and insights mined from past exam papers, all validated against your notes.
- **Built for production.** Durable queued indexing with fencing and automatic repair, exactly-once answer publication, SQL-enforced quotas, short-lived JWTs, PKCE Google sign-in, least-privilege database roles and infrastructure as code.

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
    A -->|generate| G[Groq<br/>GPT-OSS 20B / 120B]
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

## Tech stack

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS v4, react-markdown + KaTeX |
| Backend | Python, FastAPI, SQLAlchemy 2, Alembic, Pydantic, slowapi |
| Retrieval | sentence-transformers (`BAAI/bge-small-en-v1.5`, `cross-encoder/ms-marco-MiniLM-L-6-v2`), pgvector, PostgreSQL full-text search, rank-bm25 |
| Documents | pypdf, PyMuPDF, RapidOCR |
| Generation | Groq (GPT-OSS 20B / 120B), optional OpenRouter free models |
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
| `PROVIDER_RPM` / `PROVIDER_RPD` / `PROVIDER_TPD` | Deployment-wide provider request and token caps |
| `STORAGE_BACKEND` | `postgres` (default), `local` or `azure` for original files |
| `QUEUE_BACKEND` | `inline` (default) or `azure` for separate worker jobs |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` / `GOOGLE_REDIRECT_URI` | Optional Google sign-in |
| `FRONTEND_URL` / `CORS_ORIGINS` | Sign-in return target and allowed browser origins |
| `MAX_UPLOAD_MB` / `MAX_OCR_PAGES` | Upload size and OCR page limits |

Retrieval settings such as the candidate pool, score floor and diversity threshold are in [`backend/app/config.py`](backend/app/config.py), with the reasoning behind each value.

## Testing

```bash
cd backend && python -m pytest -q -m fast            # unit and contract tests
cd frontend && npm run lint && npx tsc --noEmit && npm test
```

PostgreSQL, storage, job and end-to-end suites are listed in [docs/evaluation.md](docs/evaluation.md#automated-tests). GitHub Actions runs all of them on every push, together with Bicep compilation and both Docker builds.

## Evaluation

| Configuration (220-word chunks) | Hit@3 | MRR@3 |
| --- | ---: | ---: |
| Dense only | .919 | .731 |
| **Hybrid + cross-encoder (production)** | **.977** | **.917** |

86 labeled questions over 18 documents, reproducible offline. Methodology, the ablation and the multi-hop experiment are in [docs/evaluation.md](docs/evaluation.md).

## Deployment

| Component | Service |
| --- | --- |
| Frontend | Vercel (auto-deploys `main`) |
| API, indexing worker, repair job | Azure Container Apps, defined in [`infra/azure`](infra/azure) |
| Database | Neon PostgreSQL + pgvector |
| Generation | Groq |

The API scales to zero when idle, so the first request after a quiet period takes a little longer while it starts. [docs/deployment.md](docs/deployment.md) covers provisioning, secrets, migrations, Google sign-in, operations, cost and rollback.

## Project structure

```
backend/
  app/
    routers/    HTTP endpoints: auth, courses, documents, chat, quiz, practice, insights
    rag/        loader, chunker, store (pgvector), hybrid (RRF), reranker, retriever,
                generator, verifier, llm, exam analysis, study tools
    agent/      chat turn controller, budgets, checkpoints, optional multi-hop graph
    services/   ingestion, chat run ledger, evidence, purge
    storage/    SQL, local and Azure Blob originals
    jobs/       queue worker, repair, backfill, restore
    eval/       offline benchmark harness and labeled dataset
  migrations/   Alembic revisions
  tests/        pytest suites and fixtures
frontend/
  app/          landing, auth, dashboard, course workspace, profile, benchmark
  components/   chat, citations, documents, study dialogs, UI primitives
  lib/          API and SSE client, auth, theme
infra/azure/    Bicep templates and parameter file
docs/           architecture, deployment and evaluation
```

## Limitations and roadmap

- The benchmark is small (86 questions, one synthetic course). It gives directional evidence, not a broad quality claim.
- Free-tier generation caps chat at roughly 40–60 conversations a day across all users.
- Sessions live in page memory, so a full refresh requires signing in again. HttpOnly-cookie refresh tokens are planned.
- The multi-hop planner stays off until it beats simpler controls on independently graded coursework.
