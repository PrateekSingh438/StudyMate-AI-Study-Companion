# StudyMate — AI Study Companion

[Project progress and next phase](progress.md) · [Architecture review](StudyMate-Architecture-Review.md)

A full-stack **Retrieval-Augmented Generation** app for students: upload course notes and past exam papers, then ask questions and get answers grounded **only in your own material** — with citations to the exact source page, links to related past exam questions, and an honest *"not found"* instead of a hallucination.

The retrieval pipeline is hand-built in plain Python (**no LangChain / LlamaIndex**): every stage — chunking, hybrid search, reranking, verification — is explicit, measurable, and ablatable.

**Live demo:** https://studymatewc.vercel.app · **API docs:** https://32Prateek321-studymate-api.hf.space/docs · **Benchmark:** https://studymatewc.vercel.app/benchmark

> The backend runs on a free tier that sleeps when idle; the first request after a nap can take ~30–60s (the app shows a "waking up" banner).

## Why

Generic chatbots answer exam questions from *their* training data, not *your* syllabus — and they guess when they don't know. StudyMate constrains the model to your uploaded documents, measures its own retrieval quality on a labeled test set, and fact-checks each answer against the sources before trusting it.

## Features

- **Grounded, cited chat** — answers stream token-by-token (SSE) with clickable `[S1]` citations that open the highlighted source PDF page; anything not in your documents gets a deterministic refusal.
- **Hybrid retrieval + reranking** — dense `bge-small` embeddings fused with keyword search via **Reciprocal Rank Fusion**, then a **cross-encoder** reranks a wide candidate pool. Measured: reranking lifts **MRR 0.73 → 0.96** at a **0.98 hit-rate@3**.
- **Agentic answer loop** — an adaptive router skips retrieval for small talk; an empty search triggers one bounded LLM query rewrite before giving up; a **verifier pass** checks every claim against the sources and rewrites the draft if a claim fails, surfaced as a per-answer trust badge.
- **OCR ingestion** — scanned PDFs and photos of notes are rendered (PyMuPDF) and OCR'd (RapidOCR), so image-only exam papers become searchable.
- **Study tools** — practice questions, scored quizzes, day-by-day study plans, key-topic rankings, and exam insights mined from past papers.
- **Observability** — every query emits a JSON trace (stage timings, candidate counts, score floors) on the `rag.trace` logger.
- **Production hardening** — short-lived JWTs, browser-bound Google OAuth, SQL quotas, upload limits, lazy models and leased ingestion jobs.

## Tech Stack

| Layer | Tools |
|---|---|
| Frontend | Next.js 16 (App Router), TypeScript, Tailwind CSS v4, react-markdown + KaTeX |
| Backend | FastAPI, SQLAlchemy, Pydantic, slowapi, python-jose |
| Retrieval / ML | sentence-transformers (`BAAI/bge-small-en-v1.5`, `cross-encoder/ms-marco-MiniLM-L-6-v2`), rank-bm25, pypdf, PyMuPDF, RapidOCR |
| LLM | Groq — GPT-OSS 20B / 120B |
| Data | PostgreSQL + pgvector for application state and default originals, optional local files or private Azure Blob, SQLite for local development |
| Infra | Docker · Hugging Face Spaces (API) · Vercel (frontend) · Neon (Postgres) |

## System Architecture

```mermaid
flowchart LR
    B[Browser] -->|HTTP / SSE| F[Next.js<br/>Vercel]
    F -->|REST + SSE| A[FastAPI<br/>HF Spaces, Docker]
    A --> R[RAG core<br/>plain Python]
    R -->|embed / rerank| M[sentence-transformers<br/>in-process]
    R -->|generate| G[Groq<br/>GPT-OSS 20B / 120B]
    A --> P[(PostgreSQL + pgvector<br/>Neon)]
    P --- P1[users · KBs · documents<br/>conversations · chunks + vectors<br/>raw file bytes]
```

By default, all persistent state — vectors, metadata, and uploaded file bytes — lives in Postgres, so the ephemeral container disk on the free tier can be wiped without losing data. The [Phase 5 runbook](docs/phase-5.md) covers opt-in private storage, durable jobs, recovery, measurements and the pending Azure staging gates.

## Processing Pipeline

**Ingestion** (background task; the upload request returns immediately):

```mermaid
flowchart LR
    U[Upload<br/>PDF / image] --> T{Text layer?}
    T -->|yes| X[pypdf<br/>per-page text]
    T -->|no / scan| O[PyMuPDF render<br/>+ RapidOCR]
    X --> C[Sentence-aware chunker<br/>220 words, 40 overlap]
    O --> C
    C --> E[bge-small embeddings<br/>+ contextual doc prefix]
    E --> V[(pgvector<br/>chunks table)]
```

**Query** (every chat turn):

```mermaid
flowchart TD
    Q[Question] --> RT{Adaptive router}
    RT -->|small talk / meta| CV[Answer from history<br/>no retrieval] --> S
    RT -->|study question| RW[Follow-up rewrite<br/>if context-dependent]
    RW --> H[Hybrid search: dense pgvector<br/>+ keyword FTS, fused with RRF]
    H --> RR[Cross-encoder rerank<br/>whole pool]
    RR --> FL{Above relevance floor?}
    FL -->|none survive| RE[One bounded LLM<br/>query rewrite + retry]
    RE -->|still empty| NF[Deterministic<br/>'not found']
    FL -->|yes| DD[Diversity dedup<br/>MMR-lite]
    DD --> GP[Grounded prompt<br/>with S1..Sk tags]
    GP --> S[Stream tokens over SSE]
    S --> VF[Verifier: claims vs sources<br/>one bounded revision]
    VF --> BD[Trust badge + citations<br/>+ related exam questions]
```

## Installation

### Option A — Docker (Postgres + backend + frontend)

```bash
cp .env.example .env          # set a long random SECRET_KEY
docker compose up --build
# Frontend → http://localhost:3000   Backend → http://localhost:8000/docs
```

The bundled `pgvector/pgvector:pg16` image has the vector extension preinstalled. The Linux x86-64 API build installs CPU Torch and verifies pinned model files. Allow network access during build or supply the matching public model snapshots under the ignored `backend/model-cache/`. The finished image loads models offline. Create a fresh signing key and leave the provider key empty for offline use.

### Option B — Local dev

Without a `DATABASE_URL`, the backend defaults to Postgres; point it at SQLite for a zero-setup local run (dense search falls back to an in-memory scan, keyword search to BM25):

**Backend** (Python 3.11+):
```bash
cd backend
python -m venv .venv && .venv\Scripts\activate     # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env           # set SECRET_KEY, optionally DATABASE_URL=sqlite:///./studymate.db
uvicorn app.main:app --reload --port 8000 --no-access-log
```

**Frontend** (Node 22.13+):
```bash
cd frontend
npm ci
echo "NEXT_PUBLIC_API_URL=http://localhost:8000" > .env.local
npm run dev                     # http://localhost:3000
```

**Sample data:** `python -m tests.make_sample_pdfs` writes uploadable fixture PDFs, or click **"Try a sample course"** in the app.

## Configuration (`backend/.env`)

Generate a unique key with `python -c "import secrets; print(secrets.token_hex(32))"` and store it in `SECRET_KEY`. Leave the Groq key blank for local offline tests. See [Phase 1 rollout and rollback](docs/phase-1.md) before upgrading an existing database or switching the Google callback.


| Key | Purpose |
|---|---|
| `DATABASE_URL` | `postgresql://…` (pgvector) or `sqlite:///./studymate.db` for local dev |
| `SECRET_KEY` | JWT signing secret (required in all environments) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Defaults to 30 minutes and accepts 1–60 |
| `GROQ_API_KEY` / `GROQ_MODEL` | Groq key and default model (`openai/gpt-oss-20b`) |
| `EMBED_MODEL` / `RERANK_MODEL` | sentence-transformers model ids |
| `SELF_CHECK` | Toggle the post-answer verifier pass (default on) |
| `CONTEXTUAL_EMBEDDINGS` | Prefix chunks with doc title/page before embedding (default on) |
| `MAX_UPLOAD_MB` / `MAX_OCR_PAGES` | Upload size cap and OCR page ceiling |
| `STORAGE_BACKEND` / `READ_PREFERENCE` | Default `postgres` / `legacy`. Back up the uploads volume if using `local`. |
| `QUEUE_BACKEND` | Default `inline`. See [Azurite setup](docs/phase-5.md#local-development) for separate jobs. |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` / `GOOGLE_REDIRECT_URI` | Google OAuth (optional) |
| `FRONTEND_URL` / `CORS_ORIGINS` | OAuth redirect target and allowed origins |

Retrieval knobs (`retrieve_candidates`, `rerank_score_floor`, `dedup_jaccard`, …) live in [`backend/app/config.py`](backend/app/config.py) with inline rationale.

## Project Structure

```
backend/
  app/
    main.py · config.py · database.py · models.py · schemas.py · auth.py · ratelimit.py
    routers/   auth · knowledge_bases · documents · chat · practice · quiz · insights · stats · models
    rag/       loader · chunker · store (pgvector) · hybrid (RRF) · reranker · retriever
               query_router · generator · verifier · llm · exam_linker · exam_analysis
               topic_analysis · practice · quiz · study_plan
    services/  ingest_service
    eval/      corpus.py · dataset.json · run_eval.py     # offline benchmark harness
  tests/       make_sample_pdfs.py · fixtures/
frontend/
  app/         page (landing) · login · register · dashboard · kb/[id] · profile · benchmark
  components/  ChatPanel · MessageBubble · MarkdownMessage · CitationDrawer · DocumentsPanel
               PracticeDialog · QuizDialog · StudyPlanDialog · ExamInsightsDialog
               StudyInsightsDialog · NavBar · AuthForm · Toast · ServerWaking · icons · ui · motion
  lib/         api.ts (REST + SSE client) · auth.tsx · theme.tsx
infra/azure/   synthetic staging templates and parameter bindings
docker-compose.yml · deploy/
```

## Results

```bash
cd backend
python -m app.eval.run_eval --suite historical --offline
python -m app.eval.run_eval --suite hybrid --offline
```

The offline runs check retrieval with cached models. See [benchmark setup](docs/phase-2.md) for the disposable database and fixtures. The historical report used a `{chunk_size} × {reranker}` ablation over a hand-labeled dataset (86 questions, 18 documents, k = 3) and included LLM-as-judge faithfulness. Offline checks skip the judge.

| Config | Hit-rate@3 | Recall@3 | Precision@3 | MRR | Faithfulness |
|---|---|---|---|---|---|
| 120 words, no reranker | 0.872 | 0.607 | 0.415 | 0.734 | 0.40 |
| **120 words + reranker** | **0.988** | 0.711 | 0.492 | **0.959** | 0.80 |
| 220 words, no reranker | 0.919 | 0.919 | 0.306 | 0.731 | 0.65 |
| **220 words + reranker** | 0.977 | **0.977** | 0.326 | 0.917 | 0.78 |

The cross-encoder reranker is the single highest-leverage stage: MRR rises from ~0.73 to 0.92–0.96 in every configuration. A plain-language version lives at [`/benchmark`](https://studymatewc.vercel.app/benchmark).

## Deployment

| Component | Host | Notes |
|---|---|---|
| Frontend | Vercel | Auto-deploys on push to `main` (root directory `frontend/`) |
| Backend | Hugging Face Spaces (Docker) | Synced from `backend/` via the flow in `deploy/` |
| Database | Neon | Any compatible Postgres with pgvector can use the same schema. Review migrations before startup. |

## Known Limitations

- Free-tier cold start (~30–60s after idle).
- The eval set is small (86 labeled questions) — directional evidence, not a large-scale benchmark.
- Azure staging, scale-to-zero behavior, identity permissions and billing controls await authorized verification.
- Sessions live in page memory. A full page refresh requires signing in again.

## Future Improvements

- Validate queue wake, cloud latency and resource costs against the local measurements.
- Reassess experimental multi-hop routing on independently graded coursework. Both graph features remain off by default.
- HttpOnly-cookie auth with refresh tokens.
