# StudyMate engineering review and Azure migration plan

**16 December 2026 · main at 2f15192 · working tree included · planning only**

[Audit](#4-engineering-audit) · [Graph](#8-langgraph-control-flow) · [Evaluation](#14-evaluation-design) · [Budget](#16-azure-budget) · [Roadmap](#20-six-phase-roadmap) · [Phase 1 brief](#phase-1-implementation-brief)

## 1. Executive summary

**Restore generation compatibility before adding orchestration.** Groq retired both IDs allowed by StudyMate for Free and Developer customers on August 16, 2026. The resolver silently falls back to an old ID even if configuration supplies a new one. On those tiers this blocks chat generation, rewrites, verification, quizzes, practice, insights and plans. Enterprise exceptions exist. Account entitlement and live inference remain untested. Use an explicitly validated Groq catalog, trial `openai/gpt-oss-20b` first, and expose `openai/gpt-oss-120b` only after entitlement and output tests. [Groq migration notice](https://console.groq.com/docs/deprecations) · [Model catalog](https://console.groq.com/docs/models)

**Fix the trust boundary and the document lifecycle next.** Never show a green check for an inconclusive model response. Enforce a production secret, bind OAuth to its initiating browser and publish a document’s chunks in the same transaction as its ready status. A new replica must never invalidate another worker’s live job.

**Keep one Python application.** Route straightforward questions directly to the existing retriever. Give complex requests a bounded LangGraph plan, evidence checks and one repair opportunity. Require an improvement over a simpler deterministic controller on held-out tasks. Retain the corrected linear path as the release fallback.

**Budget on running time.** With unused subscription grants, the proposed 2 vCPU / 4 GiB API and equivalently sized ingestion job share about 25 active replica-hours per month before compute charges. The regular model costs **$2.27/month**. Sustained moderate traffic reaches **$8.46/month**, exceeding the annual credit. Set a pilot target of 45 combined hours and measure usage before inviting more users. Keep Vercel, Neon and free inference conditional on their separate limits. [Azure pricing](https://azure.microsoft.com/en-us/pricing/details/container-apps/) · [Student terms](https://azure.microsoft.com/en-us/pricing/offers/ms-azr-0170p/)

## 2. Current repository understanding

**Evidence key.** “Observed” means inspected in the working tree. “Measured” means a local check during this review unless marked historical. “Risk” describes a reachable design failure inferred from code. All future settings, budgets and success thresholds are proposals. Hosted deployments, customer data, quotas and account balances were outside the checks. Source paths below are relative to the repository, with `B/` meaning `backend/app/` and `F/` meaning `frontend/`.

### Runtime and dependency inventory

- **Observed and checked locally.** Backend Docker uses Python 3.11 slim. The installed environment uses 3.12.7. Local package metadata matched the pinned lines in [requirements.txt](backend/requirements.txt) including FastAPI 0.136.3, Uvicorn 0.48.0, SQLAlchemy 2.0.50, Pydantic 2.13.4, pydantic-settings 2.14.1, email-validator 2.3.0, python-jose 3.5.0, passlib 1.7.4, bcrypt 4.0.1, python-multipart 0.0.30, python-dotenv 1.2.2 and slowapi 0.1.9. The separately ranged psycopg2-binary dependency is absent locally. PostgreSQL execution remains unverified.
- ML and document packages matched sentence-transformers 5.5.1, pgvector client 0.4.2, pypdf 6.12.2, PyMuPDF 1.27.2.3, rapidocr-onnxruntime 1.4.4, rank-bm25 0.2.2, groq 1.4.0 and NumPy 2.4.6. The server vector extension has its own version. Torch and httpx currently arrive transitively. No graph framework is declared.
- [Frontend lock](frontend/package-lock.json) resolves Next 16.2.7, React and React DOM 19.2.4, TypeScript 5.9.3, Tailwind and its PostCSS plugin 4.3.0, Framer Motion 12.40.0, react-markdown 10.1.0, rehype-katex 7.0.1, KaTeX 0.17.0, remark-gfm 4.0.1, remark-math 6.0.0, ESLint 9.39.4 and eslint-config-next 16.2.7. Node 22.13.1 locally, Node 22 Alpine in Docker. The locked Next package requires Node ≥20.9.0. Follow [frontend instructions](frontend/AGENTS.md) and the installed Next guides before implementation.
- **Configuration.** Root template feeds Compose substitution, backend template includes database, authentication, model, storage and retrieval controls. Backend settings read the working directory’s dotenv file. Compose passes selected settings and uses a different model default. Browser API origin is compiled into the frontend build. Use templates and deployment manifests to reconcile settings. Never print resolved credentials.

### Workflow map

| Path through the product | Observed control flow and storage |
|---|---|
| Register, sign in, profile | AuthForm → lib/auth → lib/api → routers/auth. Passwords use bcrypt and JWT subject resolves a user. Google callback matches by email. Hydration calls /auth/me. Profile and password mutations commit directly. |
| Course creation | Dashboard → /kb, filtered by owner. /kb/demo synchronously embeds built-in text under PDF-like names. Demo pages rely on snippet fallback. |
| Upload and extraction | DocumentsPanel uses XHR progress and two-second polling. documents.py checks extension and 25 MiB default, saves metadata, disk and DocumentFile. BackgroundTasks invokes ingest_service. pypdf preserves one-based pages. Pages below 20 characters can be rendered at 200 DPI for OCR, up to 100 by default. Photos use one page. |
| Index | chunker packs sentences per page with 220 target words and up to 40 overlap. store contextualizes title and page for embeddings, keeps display text raw, adds BGE query instruction and normalizes vectors. Both schema and measured output are 384-dimensional. |
| Search | Postgres cosine distance plus English full-text search, or SQLite NumPy scan plus in-memory BM25. Hybrid fuses ranks using 1/(60 + one-based rank). Default 40 fused candidates → cross-encoder → score ≥ −8 → Jaccard threshold 0.8 with backfill → up to five chunks. |
| Chat | POST /chat/{kb_id} → owner check → prior turns → heuristic route → optional contextual rewrite → retrieve_with_retry → prompt with local source tags → Groq stream → verifier and possible replacement → exam lookup → fresh-session persistence → done. Six recent messages feed the prompt. |
| Citations and history | generator returns 300-character snippets. MessageBubble and MarkdownMessage open CitationDrawer. Authenticated page rendering restores bytes, seeks a snippet prefix and returns PNG. Conversation detail restores citations and verification. Exam links are live metadata only. |
| Study tools | Practice and quiz use notes-only 12→6 retrieval. Exam and topic summaries and study plans read excerpts from stored chunks. The profile aggregates attempt percentages across courses. QuizDialog submits a client score. |
| Cleanup and evaluation | Retry reuses stored bytes and clears vectors. Deletion traverses several cleanup paths. Startup changes processing rows to failed and checks ready rows. Separate app/eval harness builds an in-memory corpus. The public page embeds a fixed result table. |

**Measured locally.** Production Next build completed with 11 static generation steps and a dynamic KB route. Independent tsc passed. ESLint returned 15 errors plus one warning. Backend application modules parsed. The exam fixture yielded one page and one chunk, notes two pages and two chunks. Earlier in this conversation, isolated SQLite smoke tests covered registration, ownership, upload, preview, retrieval, no-results streaming and deletion, plus synthetic scan/image OCR. The current review did not rerun database setup or migrations. Existing frontend edits and untracked skill files were preserved.

## 3. Current architecture

```mermaid
flowchart LR
    Browser[Student browser] -->|Loads app| V[Vercel Next.js]
    Browser -->|REST and POST SSE| API[FastAPI on Hugging Face Spaces]
    API --> Auth[JWT and Google OAuth]
    API --> Upload[Local files and BackgroundTasks]
    Upload --> Extract[PDF or OCR then chunks and BGE]
    Extract --> DB[(Neon PostgreSQL and pgvector)]
    API -->|Metadata and file bytes| DB
    API --> Route[Chat router and study tools]
    Route --> Search[Dense and FTS then RRF and rerank]
    Search <--> DB
    Route --> LLM[Groq]
    LLM --> Check[Verification and optional revision]
    Check --> API
    API -->|Tokens then final metadata| Browser
    Eval[Offline evaluation] --> Local[In-memory dense ranking]
```

Hosting follows repository documentation. The browser calls the API directly. The offline harness bypasses the deployed API.

## 4. Engineering audit

**Table B.** Priority order within severity starts at the top. P0 blocks the affected release, P1 is high, P2 medium, P3 low. Effort per issue is a planning estimate for one developer, S ≤1 day, M 2–3 days, L 4–6 days. Shared work overlaps. A4 numbers map to the thirteen earlier findings. A risk marked “inferred” still needs the specified integration or concurrency test.

| ID · severity · effort | Evidence and cause | Impact | Fix and regression test |
|---|---|---|---|
| 01 P0 S | B/rag/llm.py:13–31, B/routers/models.py:9, B/config.py:15, docker-compose.yml:30. Both allowed IDs retired on ordinary tiers. | Entire generative path can fail even after changing config. | One capability-aware catalog across defaults, picker and tools. Mock old preferences, unknown IDs, streaming, JSON, limits and retired responses. Confirm account support before enabling. |
| 02 P0 S · A4.1 | docker-compose.yml:27 supplies a documented fallback absent from B/main.py:36–46. Confirmed statically. | A deployment using the fallback has an untrustworthy signing key. | Fail closed in Compose and all hosted modes. Generate unique random keys. Test absent, blank, sample and valid configuration. Rotate any previously exposed deployment key. |
| 03 P1 M · A4.2 | B/routers/auth.py:108–178 accepts callback without browser binding, matches email alone and puts JWT in the redirect. | Session confusion and token exposure in URL handling. | One-use state, PKCE, verified provider identity, one-use frontend handoff. Mock mismatched, replayed and expired callbacks. Assert redirect contains no bearer. |
| 04 P1 M | B/auth.py:21–36, B/routers/auth.py:74, B/main.py:129–139, F/lib/auth.tsx:38–80. Week-long token in localStorage, broad preview origins, password changes lack revocation and transient hydration errors clear credentials. | Excess session lifetime and unnecessary logout. | Short in-memory access token, session version, precise origins and error classification. Test revocation, allowed origins, 401 vs timeout. See §18. |
| 05 P1 S · A4.3 | B/rag/verifier.py:38–44. Mocked {}, fail with empty list and pass with listed failures all yielded pass. Invalid JSON raises and is caught separately. | Users can receive false assurance. | Strict schema with cross-field rules. Missing or conflicting fields → unavailable. Keep explicit failure. Fixture-test each combination. |
| 06 P1 M · A4.4 | B/routers/chat.py:204–215, F/components/MessageBubble.tsx:15–32. One revision reuses the draft verdict. Shield appears for revised text. | Rewrite looks trusted without a second check. | Track revision separately from final verdict. Recheck changed text, verify tag mappings, display neutral legacy status. Test revision fails twice and recheck timeout. |
| 07 P1 L · A4.5–6 | B/routers/documents.py:81–98,119–160, B/rag/store.py:59–74, B/services/ingest_service.py:34–42, B/models.py:100–124. Separate commits, unenforced chunk and file references, nonunique chunk IDs. | Inferred duplicate or orphan rows, missing bytes, stale retrieval after delete. | Versioned jobs, conditional publish, unique key, foreign keys and rollback before error update. Barrier tests pause after embedding, then retry or delete. |
| 08 P1 M | B/main.py:59–92, B/routers/knowledge_bases.py:36–57. Global startup recovery and per-document queries, untracked demo ingestion. | Another replica can fail live work. Restarts scan all documents and lose tasks. | Expiring leases, targeted reconciliation and durable demo jobs. Test two startups and expired vs valid leases. |
| 09 P1 M | B/models.py:80–89, B/routers/knowledge_bases.py:74–90, B/routers/auth.py:86–105. Course deletion misses QuizAttempt FK while vector cleanup commits first. | Inferred PostgreSQL delete failure after partial cleanup. | Cascade course attempts or delete in same transaction. Shared purge plus outbox. Test deleting a course with attempts, retry cleanup and preserve other courses. |
| 10 P1 M | B/routers/chat.py:98–175,183–235, F/lib/api.ts:403–422. Raw payload, regeneration replaces latest assistant, error text enters history, EOF can look successful. | Concurrent or interrupted requests can lose an answer or persist misleading text. | Typed request, stable run IDs, versioned target, final-only commit. Test malformed request, duplicate tab, cancel, stream failure and missing done. |
| 11 P1 M | B/routers/documents.py:54–96,165–193, B/rag/loader.py:39–95. Extension and bytes checks leave pixel size, total page count and text expansion open. OCR beyond cap silently skips pages. | Resource spikes and incomplete coverage. | Stream-limit and inspect content, cap pixels/pages/text/time, isolate decoding, return skipped-page counts. Test blank, corrupt, oversized and mixed scans. |
| 12 P1 S · A4.12 | B/rag/retriever.py:63,125–133, F/lib/api.ts:49–58, B/routers/auth.py:145. Query prefixes, preview snippet URLs and provider bodies can enter logs. | Student content or provider details retained. | Use opaque source IDs in preview, sanitize before logging, strip query strings at ingress. Assert synthetic markers absent in app and access logs. |
| 13 P1 M · A4.13 | B/ratelimit.py:12–19, B/routers/insights.py:25–47, documents.py:134, knowledge_bases.py:47. Expensive insights GETs, retries and demo lack matching limits. Process-local counters and forwarded-IP assumptions. | Quota exhaustion across users and replicas. | Enforce account, organization and trusted ingress quotas. Cache by course version. Test concurrent budget claims and cache invalidation. |
| 14 P1 M | B/rag/generator.py:19–40, practice.py:13, quiz.py:30. Untrusted document text shares prompt space with instructions. | Evidence can influence behavior or claim support. | Typed, read-only tools and server scope, delimited evidence, independent citation checks. Test synthetic embedded instructions and mixed-owner fixtures. |
| 15 P1 M · A4.11 | backend/tests has a generator and two PDFs. No tracked regression suite or .github workflows. | Changes to authorization, storage and answer safety lack automated gates. | Add fast pytest and isolated Postgres jobs. Fail CI on empty collection, wrong-owner access or broken lifecycle. |
| 16 P2 M | B/rag/chunker.py:47–69 carries overlap without reserving space for the next sentence. | Measured 40-word sentence plus 220 repeated compound identifiers produced a second chunk of 260 words, 702 BGE tokens vs 512 maximum. | Trim tail to fit, split by actual tokenizer budgets with title and query allowances. Test OCR runs, code, formulas, Unicode and final page. |
| 17 P2 M | B/rag/retriever.py:38–92, hybrid.py:34–66, store.py:107–146. Backfill restores duplicates, dropped counter conflates top-k truncation. English ASCII lexical terms and approximate filters have limits. | Duplicated evidence, sparse misses and misleading metrics. | Measure unique candidates, candidate recall vs exact and skipped/backfilled counts separately. Evaluate multilingual and rare terms, filtered KBs, ties and empty BM25. |
| 18 P2 S | B/rag/query_router.py:36, B/routers/chat.py:64–86. Mixed recap and study request routed as conversational in local check. Short standalone follow-ups trigger an extra rewrite. | Missing sources or topic drift. | Require pure meta intent for bypass. Resolve actual references only. Test greeting, topic switch and combined recap plus BFS comparison. |
| 19 P2 M | B/rag/generator.py:42, exam_linker.py:6, routers/chat.py:223–261, F/components/CitationDrawer.tsx:28–42. Tags mark usage without validating support. Exam links disappear on reload. Old preview requests can race a changed selection. | Wrong page or incomplete history. | Persist evidence version and links, validate citations, cancel stale previews and revoke URLs. Test rapid switching, legacy demo, deleted document and reload. |
| 20 P2 M | B/rag/quiz.py:42–55, B/schemas.py:67, B/routers/stats.py:103–117,141–150. Invalid answer index becomes zero. Client supplies unchecked totals. Weak topics group globally. | Wrong scoring and irrelevant course suggestions. | Reject invalid questions, bound scores and filter by owner plus KB. Test malformed output, two courses with same topic and sparse attempts. |
| 21 P2 M | B/rag/exam_analysis.py:17, topic_analysis.py:25, study_plan.py:24, store.py:149. Reads all chunks, truncates leading characters and requests estimated counts. | Earlier excerpts dominate large courses. Plans ignore attempt history. | Select by document and section, track examined pages, count distinct cited questions, join course attempts. Test late exam and missing syllabus. |
| 22 P2 M | B/database.py:23–38,75–93, B/routers/chat.py:110–128, B/routers/documents.py:54. Default request session, all messages loaded, synchronous storage in async handler, startup DDL. | Pool exhaustion during streaming, blocked event loop and competing schema changes. | Bound reads, close sessions early, offload I/O, migrate once. Test open streams with pool telemetry, schema upgrades and interrupted write. |
| 23 P2 M · A4.7–8 | B/eval/run_eval.py:48,90–122,139–147. Dense-only, correct file labels, five leading judge questions. F/app/benchmark/page.tsx:25–35 embeds numbers. | Published gains cannot establish deployed hybrid or answer quality. | Version datasets, reproduce historical run and compare production adapters. Assert metric fixtures and page provenance. |
| 24 P2 S · A4.10 | Measured 15 react-hooks/set-state-in-effect errors and one unused variable. Build and typecheck pass independently. | Lint cannot gate a release. | Derive state, initialize at boundaries and synchronize external events with cleanup. Regression-test mount and reduced motion. No blanket suppressions. |
| 25 P2 M | B/rag/store.py:20, reranker.py:7, B/main.py:96–116,148. ML models load on import before warmup. F/app/layout.tsx:56 and F/app/page.tsx:819 wake API for visitors. | Slow imports, cold starts and avoidable active billing. | Inject lazy providers, bounded warmup, real readiness, no idle landing API dependency. Test import offline and public-page network calls. |
| 26 P2 S · A4.9 | DEPLOYMENT.md:21,46–51,106, README.md:110, backend/Dockerfile:1 and StudyMate-BUILD-SPEC.md:28. Old Chroma and SQLite claims, Node 18 guidance, broad deployment copy. F/Dockerfile:17 copies an absent tracked public folder. | Wrong recovery instructions, accidental inclusion of uploads or local DB, probable clean Docker failure. | Build from explicit allowlist, reconcile templates, remove obsolete copy or ensure folder in build, run clean builds. Docker failure inferred. |
| 27 P3 S | F/components/ServerWaking.tsx:12–56 simulates boot stages. F/components/DocumentsPanel.tsx:44–47 polls on an interval. | Misleading statuses, overlapping refreshes and stale lists. | Show observed state, use single-flight polling with backoff, pause hidden tabs. Test slow response and navigation. |

**Lint inventory** under frontend. app/benchmark/page.tsx:65, app/dashboard/page.tsx:42, app/profile/page.tsx:65, components/AuthForm.tsx:31, ChatPanel.tsx:130, CitationDrawer.tsx:29, DocumentsPanel.tsx:39, ExamInsightsDialog.tsx:29, motion.tsx:32/78/97, ServerWaking.tsx:53, StudyInsightsDialog.tsx:36, lib/auth.tsx:42 and lib/theme.tsx:17. Warning at app/page.tsx:211. This covers the working tree including existing edits. No attribution to a particular commit.

**Positive controls to preserve.** Course and document routes query the owner, conversation detail joins through the course, chat checks the course before history, and quiz-attempt writes verify course ownership. Retain these checks at every new tool, job and resume boundary. Current render and ingestion caps, deterministic empty-result refusal, citation-tag removal from previous turns and optional exam metadata are useful starting points. [FastAPI dependency lifetime](https://fastapi.tiangolo.com/advanced/advanced-dependencies/) · [pgvector filtered scans](https://github.com/pgvector/pgvector#filtering)

## 5. Keep, refactor, replace or defer

**Table A**

| Component today | Decision | Reason and intended benefit | Change risk |
|---|---|---|---|
| Next App Router, visual design, Markdown, KaTeX, dialogs | Keep | Users retain established workflows and mobile UI | Low |
| Browser API, state and auth | Refactor | One session/error policy for fetch, XHR, preview and stream | Medium |
| FastAPI routers and SQLAlchemy | Keep and slim | Move repeated owner checks and transaction rules to shared dependencies and services | Medium |
| pypdf, PyMuPDF, RapidOCR | Keep, isolate | CPU cost and untrusted input require resource controls | Medium |
| Sentence chunks and contextual BGE | Refactor | Token-safe packing and reproducible index versions | High if reindexed in place |
| pgvector, FTS, BM25, RRF, reranker | Keep | Explicit measurable algorithms. Tune from evidence | Low |
| Llama-only catalog and verifier parsing | Replace | Restore model availability and accurate verdicts | High, test changed output |
| Router, retry and chat handler | Refactor | One controller owns budgets, feature dispatch and persistence | Medium |
| Existing exam and study modules | Refactor | Share evidence, improve coverage and structured outputs | Medium |
| In-process ingestion and blanket restart repair | Replace in stages | Durable claim and recoverable processing | High |
| Database file bytes | Migrate with fallback | Reduce large reads and database growth | High |
| Startup migrations and static benchmark table | Replace | Reversible releases and reproducible results | Medium |
| HF API deployment | Retain during cutover, then retire | Recovery window for the Azure revision | Medium |
| Vercel and Neon | Keep initially | Avoid simultaneous provider and data moves | Low |
| General agent teams, unrestricted memory, paid telemetry | Defer | No measured benefit to a student workflow yet | Low |

## 6. Recommended target architecture

**Table C.** Maintain a modular monolith from one repository and image. Run the API and finite job with different entry points and identities. Expose one public API. Business logic stays in Python services that accept typed inputs. Existing dialogs call those services directly. The graph reuses the same functions without internal HTTP calls.

| Decision | Select | Alternatives and decision rule |
|---|---|---|
| Orchestration | LangGraph StateGraph for compound, dependent or recoverable work | Deterministic service for direct turns. One planner is enough. Keep Groq SDK and explicit Python adapters. |
| Search and data | Existing Neon PostgreSQL + vector extension + FTS | Move to Azure Flexible Server only after measured latency or capacity pressure and verified funding. Keep SQLite plus BM25 for local use. |
| Runtime | Container Apps Consumption API and event job | An always-running worker consumes idle credits. Database-only leases recover work when a process is awake. A queue can wake a stopped worker. |
| Work delivery | SQL job and outbox plus Storage Queue wake-ups | Database is authoritative. A small scheduled reconciler covers missed notifications. A separate worker deployment becomes worthwhile only with sustained batches. |
| Originals | Azure GPv2 private Hot LRS Blob | SQLite/local files for development, PostgreSQL fallback for legacy bytes. Neon object storage is another option if Azure ends. |
| Frontend | Vercel if personal use is eligible | Static Web Apps hybrid Next support is preview with a 250 MB limit. Pure static export would require handling dynamic KB routes and image generation. Run a parity build before any switch. |
| Release and identity | GitHub Actions, GHCR, OIDC and managed identities | Use ACR Standard if its grant is verified and removes registry credentials at acceptable exit cost. |
| Operations | Structured logs and platform metrics | Add sampled Azure Monitor traces only for a demonstrated diagnostic gap. |

**Provider compatibility gate.** The installed Groq SDK exposes `max_completion_tokens`, `reasoning_effort` and `include_reasoning`. The actual resolver rejected the proposed 20B ID in an offline check. Adapt the allowlist, Compose, templates and /models response together. Preserve the frontend’s saved-ID validation. Use low reasoning effort where supported, suppress reasoning output, budget completion tokens including hidden work and emit only final content deltas. Keep structured checks as separate non-streaming calls with validated schemas. Mock empty content, truncated JSON and a retired-model response. Confirm actual entitlement and behavior in a separately approved smoke test. [Groq controls](https://console.groq.com/docs/reasoning) · [Structured output](https://console.groq.com/docs/structured-outputs)

**Dependency proposal.** Versions below are starting constraints based on published metadata accessed on December 16. Resolve and lock exact artifacts on Linux Python 3.11 and local 3.12 in the implementation phase. Compatibility is metadata-level until install, import and integration gates pass.

| Introduce | Constraint | Why |
|---|---|---|
| Phase 1 | `pytest>=9.2,<10`, `alembic>=1.20.1,<2`, explicit `httpx>=0.28.1,<0.29` initially, pin tested `psycopg2-binary>=2.9,<3` | Fixtures, controlled schema evolution, declared OAuth client and current SQLAlchemy driver. Check TestClient transport deprecation with the actual Starlette lock. |
| Phase 3 | `langgraph>=1.3.3,<1.4` | Requires Python ≥3.11, core ≥1.4.7 and <2, Pydantic ≥2.7.4. Current Pydantic qualifies. Avoid adding a separate full LangChain distribution. |
| Phase 4 | `langgraph-checkpoint-postgres>=3.3,<3.4`, `psycopg[binary,pool]>=3.3.10,<3.4` | Graph and saver share checkpoint ≥4.3 and <5. Saver needs psycopg 3 and its pool. Keep SQLAlchemy driver explicit during coexistence. |
| Phase 5 | `azure-storage-blob>=12.31.1,<13`, `azure-storage-queue>=12.18.2,<13`, `azure-identity>=1.27.1,<2` | Blob, durable notifications and Entra tokens. Resolve azure-core ≥1.38.3. Use sync clients in a bounded executor initially. |

Check provider SDK, Python, CPU Torch, ONNX, NumPy and OpenCV together. Pin the exact successful Torch CPU build and tokenizer/model commits after the container test. CI runs dependency validation on clean installs. [Graph metadata](https://pypi.org/pypi/langgraph/json) · [Saver metadata](https://pypi.org/pypi/langgraph-checkpoint-postgres/json) · [Psycopg](https://pypi.org/project/psycopg/) · [Azure libraries](https://pypi.org/project/azure-storage-queue/) · [Next.js hosting](https://learn.microsoft.com/en-us/azure/static-web-apps/deploy-nextjs-hybrid)

## 7. Azure cloud architecture

```mermaid
flowchart TB
    Browser[Browser in India] --> Web[Vercel Next.js]
    Browser -->|HTTPS REST and POST SSE| API[ACA Consumption API 0 to 1]
    API --> Auth[Google OAuth]
    API --> Core[Python services and optional StateGraph]
    Core --> Local[CPU embedding and reranking]
    Core -->|Selected evidence| Groq[Groq inference]
    Core -->|TLS| PG[(Neon pgvector FTS and run state)]
    API -->|Managed identity| Blob[(Private Blob originals)]
    API -->|Commit document and outbox| PG
    API -->|Wake up| Q[Azure Storage Queue]
    Repair[Scheduled reconciliation job] --> PG
    Repair --> Q
    Q -->|Scale rule| Job[ACA event job 0 to 1]
    Job -->|Claim and publish| PG
    Job -->|Read| Blob
    Job --> OCR[OCR chunk and embed]
    API --> Logs[Redacted telemetry]
    Job --> Logs
    GH[GitHub Actions OIDC] -->|Approved revision| API
    GH -->|Approved job image| Job
```

Keep Blob and queue in the API region. Use separate staging resources and synthetic data. No revision gets two active job owners for the same document. Domain authorization happens before tool invocation, with a final ownership and document-version check before publication.

## 8. LangGraph control flow

**Entry policy.** Validate authentication, request size, selected KB, conversation, quota and idempotency in FastAPI. Create the run before processing. A shared pure router handles explicit UI intent, whole-turn pleasantries, clear single-topic questions, simple source filters, follow-ups and ambiguous requests. Direct calls use the same search, validation and commit services shown below. Complex comparisons, multi-source questions, dependencies and personalized plans enter StateGraph behind a per-course flag. Uncertain intent may use the planning call once. Insufficient context asks one specific clarifying question and ends the turn.

```mermaid
flowchart TD
    Start([START]) --> Admit[Authorize and reserve run]
    Admit --> Route{Intent and references}
    Route -->|Pure greeting or history| Talk[Scoped conversational answer]
    Route -->|Ambiguous| Clarify[Ask for missing detail]
    Route -->|Direct study turn| Search[Scoped retrieval or analytics]
    Route -->|Compound| Plan[Validate bounded task DAG]
    Plan -->|Invalid| Clarify
    Plan -->|Ready tasks| Search
    Search --> Grade{Merge and grade coverage}
    Grade -->|Ready dependent task within cap| Search
    Grade -->|Missing and rewrite unused| Rewrite[Rewrite missing facet once]
    Rewrite --> Search
    Grade -->|No usable evidence| Refuse[Grounded refusal]
    Grade -->|Complete or supported subset| Draft[Compose or generate study artifact]
    Draft --> Validate{Schema and tags}
    Validate -->|Valid| Verify{Check supported claims}
    Validate -->|Invalid| Repair{Revision available}
    Verify -->|Failed| Repair
    Repair -->|Once| Revise[Revise from same evidence]
    Revise --> Validate
    Repair -->|Exhausted| Safe[Remove unsupported claims or refuse]
    Verify -->|Unavailable| Safe
    Verify -->|Pass| Finish[Commit once]
    Safe --> Finish
    Talk --> Finish
    Clarify --> Finish
    Refuse --> Finish
    Admit -->|Rejected| Stop([END])
    Finish --> Stop
    Guard[Deadline cancellation or provider fault] --> Fault[Mark incomplete and preserve previous answer]
    Fault --> Stop
```

The deadline guard wraps every node and each external await. The diagram shows a shared exception exit. The execution wrapper reserves finalization time and catches recursion-limit errors outside the graph. Provider failure is a service error. Empty valid retrieval produces the canonical refusal. Evidence for only some requested topics produces a cited partial answer with an explicit missing section.

**Example.** For “Compare BFS and DFS, explain complexity, show exam appearances and write three practice questions”, plan two independent searches for note evidence and past paper questions. A third dependent task constructs the comparison and practice items using the merged evidence. When a second hop needs a discovered concept, resolve that concept to a short validated search term, then use the next wave. Carry the exam question ID, document version and page into each result. If papers are absent, explain that gap, answer supported theory and label generated questions as practice. Count distinct observed paper questions. A syllabus gap requires a supplied syllabus or topic list. Avoid predicting future papers.

### Node specification

Times are proposed per-invocation ceilings, further clipped by the run budget. Output token caps include any reasoning tokens the provider counts. Unless specified, nodes perform zero retries, execute serially, call no model and have no external write. Checkpoint writes are managed separately. All nodes receive scoped runtime dependencies from FastAPI.

| Node | Reads → writes and dependency | Limit and concurrency | Failure or edge |
|---|---|---|---|
| Admit / context | Principal, KB, request → run, history IDs, expiry via SQL | 3 s, short transaction and one idempotent conflict lookup | 401/404/409/429 before stream. Existing key returns prior state |
| Route | Question, last six bounded turns and intent → route, references | 100 ms local. Obvious references use history. Optional rewrite shares rewrite budget | Greeting, clarify, direct, plan |
| Talk | History and meta request → answer | Static greeting or one 6 s / 180-token call | No academic claims. Unavailable → retryable error |
| Plan | Intent, permitted operations → ordered acyclic subtasks | Rules first, at most one 8 s / 300-token structured call | Reject unknown tools, cycles, extra tasks. Use safe direct route or clarify |
| Search / read | Ready task and scope → evidence references and analytics | 8 s/search, 2 s analytics. Two independent I/O operations, one CPU inference at a time | Empty → grade. Timeout → explicit unavailable facet |
| Merge / grade | Task results → coverage, missing facets, next frontier | 250 ms local. Max two planned search waves and one repair wave | Pending dependencies, rewrite, refusal or draft |
| Rewrite | Missing facet and short context → revised query | One 5 s / 64-token call globally or deterministic normalization | Same or empty query → stop retry and use supported subset |
| Draft | Ordered evidence, task and constraints → text or one typed artifact | One model call, 14 s / 650 simple or 25 s / 1100 complex. Stream text only | Artifact validation failure → repair. Stream interruption → fault |
| Validate | Final tag map, draft, artifact → invalid tags and schema issues | 200 ms, run after every draft | Invalid → repair. Valid → verify |
| Verify | Claim sentences and cited spans → verdict and claim IDs | One 9 s / 300-token structured call per draft, two total | Strict pass → finish. Failure → repair. Invalid response → unavailable |
| Repair / revise | Draft, invalid claim IDs, same evidence → replacement | One 14 s / 650-token call, buffered | Revalidate and recheck. No budget → safe output |
| Clarify / refuse / safe | Missing inputs or unresolved claims → explicit message | 100 ms deterministic | Omit unverified claims, offer source excerpts, or use canonical refusal |
| Commit / fault | Version, run and result → terminal state via SQL | Reserve 3 s, one guarded repeat of same write after ambiguous outcome | Send done only after commit. Failed commit → error and reconcile by run ID |

### Global budgets

| Counter per admitted turn | Simple | Complex |
|---|---:|---:|
| Graph super-step ceiling when graphed / node invocations including parallel work | 16 / 18 | 24 / 30 |
| Subtasks / parallel searches / CPU slots | 1 / 1 / 1 | 3 / 2 / 1 |
| Tool entries including validators and optional exam read | 7 | 12 |
| Search executions including reformulation and exam links | 3 | 5 |
| Rewrites / revisions / verification attempts | 1 / 1 / 2 | 1 / 1 / 2 |
| Fused candidates per search / unique prompt chunks | 40 / 5 | 40 / 8 |
| Input tokens per model call / generated tokens summed across calls | 2,200 / 1,800 | 3,200 / 2,800 |
| Total model calls including provider retries | 4 | 6 |
| Total metered tokens including repeated prompts | 5,500 | 7,200 |
| End-to-end server deadline after admission | 40 s | 75 s |

These are independent ceilings. The first exhausted limit wins. Debit model input and reserve maximum output atomically before calling. Reconcile against actual usage and charge the reservation on uncertain outcomes. Reserve checking capacity before streaming. Disable SDK auto-retries. Permit one transient pre-token retry only inside the same call and time budget. Never retry mid-stream. Allocate worker allowances before fan-out, expire them on cancellation. A provider-wide limiter also checks rolling minute/day capacity across users. The small token budget favors focused evidence. A large quiz or 30-day plan may need a shorter offered scope or explicitly requested continuation. Preserve existing dialog ranges and validate all requested days before declaring success. [Groq limits](https://console.groq.com/docs/rate-limits) · [Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)

## 9. State schema and tool contracts

**Proposed type sketch.** Use a TypedDict for partial state updates and strict Pydantic models with unknown fields forbidden for all external outputs. Separate confidential runtime objects from serializable state.

```text
Runtime = authenticated principal, owner-scoped repository, provider, limiter,
          monotonic clock, cancellation signal, redacted event sink
Scope   = user_id, kb_id, conversation_id, course_version, auth_version
Task    = id, operation enum, facet, depends_on[], query_ref, status
Ref     = document_id, version, page, chunk_id, span, content_hash, doc_type,
          dense_rank?, sparse_rank?, rerank_score, task_ids[]
Check   = verdict(pass | fail | unavailable), claim_ids[], unsupported_ids[],
          citation_errors[], revised, checked_answer_hash?
State   = schema_version, scope, request_id, run_id, target_message_id?,
          original_question_ref, contextual_query_ref, history_ids[], intent,
          tasks_by_id, results_by_task, evidence_by_key, coverage_by_facet,
          missing[], tag_to_ref, draft_ref?, final_answer_ref?, verification?,
          wave, rewrites, revisions, tool_count, model_count, tokens_reserved,
          tokens_used, elapsed_ms, expires_at, budget_remaining, error_code?, status
```

Resolve refs to protected run payloads only after reauthorizing. Store raw questions once in the canonical user turn or pending request. Keep draft text in short-lived scoped storage only when resume needs it. Save no tokens, DB connections, hidden reasoning or full course contents in state.

A task reducer merges immutable results by task ID and attempt generation. Ignore equal replayed updates, reject conflicting duplicates. Merge evidence by document/version/page/chunk/span, union covered tasks, retain each ranking signal. Assign tags once after sorting by required facet, rank and stable source key. Cap repeated document evidence after each necessary facet has a source. Empty slots are fine. A single coordinator owns budget counters, coverage and final text. A validated plan has at most three tasks, two dependency levels and no dynamic discovery of new tools. Parallel branches use separate sessions and return partial updates.

**Table D.** Each retrieval call below is read-only, warmed CPU bounded by §8, requires a server-owned KB scope and returns typed references. Analytics additionally require the matching user. Generated artifacts have zero persistent effects within a tool, use the draft call allocation and return validated output or an explicit failure. Never permit a model to supply the effective user, storage key, SQL, URL or execution identity. Count one dispatch per operation and charge all nested work, with no hidden second retrieval. Reuse an existing per-run result on replay.

| Tool and implementation | Validated arguments → result | Bound, failure and test |
|---|---|---|
| search_notes / search_exam_papers → rag/retriever.retrieve | query ≤512 chars, fixed notes or exam filter, k → Ref[] | 40 candidates, k≤5 per task, 8 s. Empty is valid. Assert strict type and KB containment |
| retrieve_evidence → hybrid_search, rerank, diversity | normalized query, allowed scope, k → ordered Ref[] | Mixed scope only for a mixed task. Floor and dedup once. Compare exact and approximate ranks |
| find_related_exam_questions → exam_linker | query or prior exam refs → up to three page-linked excerpts | Reuse previous refs. Optional read can fail independently. Test no papers, reload and stale links |
| analyze_exam_topics → exam_analysis and topic_analysis | bounded question IDs and syllabus IDs → distinct counts, examined/total, examples | Prefer pre-extracted question IDs grouped across overlap. Limit to 100 IDs per page of results, 2 s. Unknown totals stay unknown. Test repeated question spans |
| get_weak_topics → extract stats aggregation | course scope and window ≤90 days → topic, percentage, count, recency | Up to 100 attempts and five topics. Test same-name topics across courses and missing records |
| generate_quiz → quiz generation split from retrieval | topic, 1–15, refs → validated MCQs with source tags | Four distinct options, valid one-answer index and explanation. Reject partial or ambiguous result. Test invalid index |
| generate_practice_questions → practice | topic, bounded n, refs → questions, answers and tags | Mirror route constraints, count exactly. Expose unsupported topics. Test mixed task with absent exams |
| create_study_plan → study_plan | 1–30 days, 1–12 hours, evidence, attempts → ordered day tasks | Check contiguous dates, hours, source tags and realistic workload. No inferred scores. Test empty attempts and long plan limits |
| validate_citations → generator and chat tag functions | answer, tag map, source versions → validity and cited spans | 200 ms deterministic. Unknown or deleted sources fail. Test invented tags and stale versions |
| verify_answer → verifier.self_check | answer hash, claims, cited refs → Check | Maximum two calls per run. Explicit pass requires complete coverage and no conflicts. Test malformed JSON, source mismatch and failed revision |

**Personalization policy.** Use course-scoped topic scores as self-reported signals. With fewer than two attempts for a topic, report limited evidence and suggest a diagnostic quiz. Otherwise combine recent weighted performance, distinct observed exam frequency and note coverage. A proposed first experiment ranks normalized weakness 50%, examination coverage 30%, notes coverage 20%, redistributing absent signals. Expose counts and rationale. Advanced mastery would require stable question IDs, actual responses, difficulty, server scoring and longitudinal evidence. Keep all generated schedules as drafts. Introduce an approval interrupt only for a future user-requested persistent replacement or bulk edit. Recheck auth, object version and idempotency on resume. [Interrupt semantics](https://docs.langchain.com/oss/python/langgraph/interrupts)

## 10. Persistence and checkpointing

- **Canonical history.** SQL conversations and messages own the transcript. Allocate conversation, request and run IDs transactionally before SSE. Preserve existing integer conversation IDs. Use a random UUID as the saver thread per resumable run, mapped to a course and conversation in chat_runs. Reconstruct bounded context from messages at each new turn. Simple turns need only SQL run status.
- **Exactly one publication.** Unique (owner, request_id) with a normalized request digest. A matching retry reads current status or final result. Different content with the same key returns 409. Use a partial unique active-run constraint per conversation with lease expiry. Another tab gets 409 and a refresh action. Capture expected conversation version. Regenerate names the target assistant and associated original question. Swap the answer only on successful compare-and-set. No duplicate user turn.
- **Recovery.** Save compact progress after planning, each completed search wave and validated output through the saver’s graph boundaries. Reuse completed operation receipts keyed by run, node and input digest. Reauthorize the user, check source versions, absolute expiry, cancellation and remaining budgets at resume. A deleted or changed course invalidates old evidence. On an ambiguous external call, account for possible duplicate billing. Provider execution can occur more than once. The DB enforces one visible result.
- **Retention.** Resume for up to 15 minutes following an interruption within the original compute and token budget. Offline wait may extend wall-clock availability, never active time. Prune completed checkpoints after 24 hours and abandoned state after the resume window. Delete by mapped thread on conversation, KB or user purge. Invalidate affected runs when a document disappears. Track failed purges in a retryable outbox. Cap checkpoint storage at 50 MB and bypass optional checkpointing when close to the DB budget.
- **Connections.** Initially use SQLAlchemy sync sessions in bounded threads, pool 3 + 1 overflow per API, 1 + 0 per job, 2-second checkout timeout, pre-ping, TLS and no session shared across tasks. Use Neon pooled host for ordinary SQL. A separate small direct psycopg3 pool, min 0, max 2, services the saver with autocommit and dict-row mapping. Treat session-specific setup and migration locks as direct-connection operations. Account for old and new revisions simultaneously. Confirm actual capacity. Execute saver setup once under the release migration lock. Local in-memory saver tests cover logic, Postgres tests cover durable restart. [Postgres saver](https://pypi.org/project/langgraph-checkpoint-postgres/) · [Neon pooling](https://neon.com/docs/connect/connection-pooling) · [Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)

## 11. Streaming protocol and frontend integration

Keep POST `/chat/{kb_id}`, Bearer auth and fetch streaming. Version 1 remains the default. Version 2 opts in via request body `stream_version: 2` and client-generated `request_id`. Keep the token content string and terminal done fields including optional full replacement. Every event uses one JSON data line followed by a blank line. Example IDs are shortened. The sample demonstrates a revised turn. Alternative terminal frames follow separately.

```text
data: {"v":2,"type":"run_started","request_id":"q1","run_id":"r1","seq":1,"conversation_id":42}

data: {"v":2,"type":"status","request_id":"q1","run_id":"r1","seq":2,"stage":"planning"}

data: {"v":2,"type":"tool_started","request_id":"q1","run_id":"r1","seq":3,"tool":"search_notes","task_id":"t1"}

data: {"v":2,"type":"tool_completed","request_id":"q1","run_id":"r1","seq":4,"tool":"search_notes","task_id":"t1","count":1}

data: {"v":2,"type":"evidence_ready","request_id":"q1","run_id":"r1","seq":5,"source_count":1,"partial":false}

data: {"v":2,"type":"token","request_id":"q1","run_id":"r1","seq":6,"content":"BFS uses a stack [S1].","provisional":true}

data: {"v":2,"type":"verifying","request_id":"q1","run_id":"r1","seq":7,"attempt":1}

data: {"v":2,"type":"revision","request_id":"q1","run_id":"r1","seq":8,"stage":"rechecking"}

data: {"v":2,"type":"verifying","request_id":"q1","run_id":"r1","seq":9,"attempt":2}

data: {"v":2,"type":"done","request_id":"q1","run_id":"r1","seq":10,"conversation_id":42,"route":"retrieval","content":"BFS uses a queue [S1].","citations":[{"tag":"S1","source_file":"Notes.pdf","doc_id":7,"page":2,"doc_type":"notes","snippet":"BFS uses a queue.","used":true}],"exam_links":[],"verification":{"verdict":"pass","revised":true,"unsupported":[]}}

```

```json
{"v":2,"type":"error","request_id":"q2","run_id":"r2","seq":4,"code":"provider_limited","retryable":true,"retry_after_s":30}
```
```json
{"v":2,"type":"cancelled","request_id":"q3","run_id":"r3","seq":4,"conversation_id":42}
```

```mermaid
sequenceDiagram
    participant UI as ChatPanel
    participant API as FastAPI
    participant DB as Postgres
    participant G as Controller
    participant L as Groq
    UI->>API: POST with request ID
    API->>DB: Authorize, reserve run and close session
    API-->>UI: run_started
    API->>G: Dispatch bounded route
    G-->>UI: Status and evidence via API
    G->>L: Generate with selected sources
    L-->>G: Draft tokens
    G-->>UI: Provisional text via API
    alt Cancel or disconnect
        API->>G: Cancel future work and close provider stream
        API->>DB: Mark cancelled or interrupted
        API-->>UI: cancelled if connected
    else Complete
        G->>G: Validate and optionally revise once
        G->>DB: Publish answer if run and sources still current
        DB-->>API: Commit confirmed
        API-->>UI: done with canonical text and metadata
    else Provider failure
        API->>DB: Mark failed and preserve previous answer
        API-->>UI: error
    end
```

**Ordering and recovery.** Use one writer assigning monotonically increasing sequence numbers per run. Interleave independent tool pairs by task ID. Emit exactly one terminal frame on a healthy connection. Validate HTTP failures before opening the stream. After opening, use typed errors for v2. V1 retains its readable fallback plus done for handled failures, excludes failure text from future context and uses null verification for inconclusive results. Deploy clients able to recognize both formats before enabling new graph traffic.

- Return `text/event-stream`, `Cache-Control: no-cache, no-transform`, turn off proxy buffering/compression on this path, flush frames and send SSE comment heartbeats every 15 seconds. Respect the documented 240-second ingress timeout. Test actual cold start plus stream behind the selected proxy. [ACA ingress](https://learn.microsoft.com/en-us/azure/container-apps/ingress-overview)
- Reader handles arbitrary UTF-8 boundaries, CRLF, comments, malformed frames, old runs, repeats and unknown additive event types. Terminal-less EOF, sequence gaps or broken streams show interrupted status. Query an owner-checked `GET /chat/runs/{run_id}` snapshot. Reuse request ID if disconnected before receiving run ID. No automatic resubmission of a paid or ambiguous action. No per-token DB writes.
- Stop sends an idempotent cancellation request then aborts reading. Check disconnect before each stage, release resources and discard late callbacks. Retain partial text locally as incomplete. If commit already won, load canonical history. Resume only explicitly and within the recorded window. Late results never overwrite a newly selected conversation.
- **UI decision.** Provisional text yields earlier feedback and risks showing a wrong draft. Mark it “Checking sources”, withhold trust and copy affordances until finalization, then atomically replace text, citations and badge. Buffer graded quizzes, conflicting evidence and structured plans until validated. This delays first content but protects answer keys and complex artifacts. Use a single aria-live status row, real stage labels, reduced motion, current theme and existing mobile layout. Preserve Markdown, KaTeX, source drawer, Stop, Regenerate and dialogs. Show public status only. [Streaming](https://docs.langchain.com/oss/python/langgraph/streaming)

## 12. Database and document storage

### Data integrity and durable processing

Introduce Alembic. Compare the existing schema against the baseline before stamping. Expand with nullable metadata, backfill in batches, inspect orphans/duplicates and quarantine uncertain records before adding constraints. Use explicit FKs with cascades for attempts, chunks and files, validate course consistency with paired keys and enforce uniqueness by document/version/chunk index. Add document status, active version, ingest generation, hash, bytes, storage location, error code and coverage. New job records carry attempt count, available time, lease owner, expiry and fencing token. Index due jobs and published version lookups. Readers join the active version and exclude tombstones in dense, lexical and analytics paths. Any index rebuild publishes a complete version before retiring its predecessor.

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant B as Blob
    participant P as PostgreSQL
    participant Q as Queue
    participant W as ACA job
    C->>A: Upload with idempotency key
    A->>P: Authorize and reserve document version
    A->>B: Stream private object and calculate hash
    A->>P: Commit verified metadata, job and outbox
    A-->>C: Processing and document ID
    A->>Q: Publish wake-up from outbox
    Q-->>W: Start job and receive message
    W->>P: Claim with generation and expiring lease
    W->>B: Read and verify bytes
    W->>W: Extract, OCR, chunk and embed
    alt Current generation and live lease
        W->>P: Commit chunks, ready status and completed job together
        W->>Q: Acknowledge after commit
    else Deleted or stale
        W->>P: Discard or mark superseded
        W->>Q: Acknowledge stale delivery
    else Transient error
        W->>P: Record failure, schedule bounded retry
        W->>Q: Release for later delivery
    end
    C->>A: Poll status with backoff
```

**First implementation.** Keep existing PostgreSQL bytes during stabilization. Use one transaction for metadata, file and job, use disk only as a replaceable cache. Run the same claim function via current background work initially. Recover expired work on startup and on a bounded timer. Use a compare-and-set on SQLite and row locks or SKIP LOCKED on Postgres. Prevent a second retry while processing. Provide visible pending and failed states.

**Azure version.** Queue messages contain opaque job ID and generation only. Dispatch from the transactional outbox immediately after commit and retry on active requests. A lightweight scheduled repair job every six hours sweeps missed dispatches, expired leases and pending deletions. Manual retry can re-wake a stranded job immediately. If the API dies before sending, recovery can take up to the sweep interval plus startup. Measure this trade-off before shortening the interval. Keep reconciliation independent of ML imports and record its effect on Neon wake time.

Use 120-second visibility and lease with heartbeat every 30 seconds, refresh the queue receipt, cancel stale owners, and cap a job at 15 minutes. Start with 1 job execution per polling interval, 1 replica per execution, no platform retry multiplication. Protect global capacity with a DB admission slot because overlapping jobs can still launch. Retry transient work up to three total attempts with 30 and 120 second backoff. Permanent decode errors or exhausted attempts go to failed status with sanitized reason and quarantined metadata. A duplicate after commit observes completion and acknowledges. If a lease is lost, publishing must update zero rows and roll back. Renew leases independently of CPU-heavy work. [Jobs](https://learn.microsoft.com/en-us/azure/container-apps/jobs) · [Queue storage](https://learn.microsoft.com/en-us/azure/storage/queues/storage-queues-introduction)

### Blob migration and deletion

```mermaid
flowchart LR
    Legacy[DocumentFile and local cache] --> Adapter[Deploy compatible storage reader]
    Adapter --> New[Enable new Blob writes]
    New --> Batch[Copy old records in small batches]
    Batch --> Verify{Hash size and version match}
    Verify -->|No| Retry[Keep legacy authoritative and retry]
    Retry --> Batch
    Verify -->|Yes| Preview[Test preview and reingest]
    Preview -->|Pass| Switch[Prefer Blob for verified rows]
    Preview -->|Fail| Retry
    Switch --> Hold[Observe through rollback window]
    Hold -->|Regression| Back[Restore compatible reader and legacy preference]
    Hold -->|Explicit approval| Retire[Retire verified legacy bytes]
```

- Private GPv2 Hot LRS, public access disabled, HTTPS and managed identity. Use opaque `tenantUUID/kbUUID/docUUID/versionUUID` keys with content type, size, SHA-256 and ETag in SQL. Keep original filename in DB. API streams into bounded temporary storage or block upload, rejects invalid content and verifies bytes before publication. Use exclusive writes and compare ETags on retry. Expire stale reservations, uncommitted or abandoned staging data after 24 hours. Originals follow user retention. Never blanket-expire live course content.
- Start at 25 MiB/file, 100 MiB/user, 3 GB overall, 200 total pages, 100 OCR pages, 20 megapixels per decoded page and two million extracted characters/document. Treat all as pilot settings. Validate format before full decode, cap memory/time in a process, render one page at a time, downscale large scans or report partial ingestion explicitly. Use random temporary files with cleanup on exit. Render previews by owner-validated source reference. For a scan without a searchable layer, show the correct page plus snippet.
- Backfill 10 rows or 50 MiB at a time under transfer quotas. Stream the existing bytes, recompute a read-back digest and conditionally set verified metadata only for the same live generation. Resume by cursor plus per-row state. Maintain count, byte and failure manifests. For demos mark snippet-only, for absent bytes report recovery needed. No re-embedding for unchanged source bytes.
- Switch verified reads gradually after every eligible row matches. Validate preview, OCR retry and deletion for each format. Use fallback only for a still-authorized legacy record with verified matching content. Never restore a tombstone or bypass a permission error. Keep legacy bytes at least 14 days and require explicit approval for retirement. New Blob-only rows require a Blob-aware rollback build or verified reverse-copy before restoring an old deployment.
- Delete logically first. In the same SQL transaction remove active evidence, cancel jobs and enqueue object, checkpoint and cache cleanup. Remove dependent attempts on KB deletion. Account data purge includes course records, conversations, quiz data, derived metadata and run state. Keep only minimal deletion receipts. Retry physical removal and reconcile manifests daily. Revoke access immediately, target purge within 24 hours, disclose any finite backup retention. Provide separate account deletion if required because today the data purge keeps the account. LRS protects against local hardware loss only. Test encrypted offline backup and restore with synthetic records, including replaying tombstones.

## 13. Automated testing and CI

**Future tests and commands.** The PR suite must run offline after dependencies and fixtures are present. No customer DB, hosted API, cloud credentials or model downloads in this lane. Unit-test time starts at process launch and includes collection. A 20-second target is plausible only after removing import-time model construction.

| Lane | Fixtures and tests | Gate and expected duration after setup |
|---|---|---|
| pytest fast | App factory with explicit test settings, fail-on-network transport, fake clock and typed Groq replies. Lazy embedder, reranker, OCR engine and provider injected before imports. Small known 384-D unit vectors, deterministic score map, synthetic PDF/page objects, tmp_path and SQLite with FK enforcement. | Zero requests to external services, zero flaky retries, no empty collection. Aim <20 s including import on Linux. |
| Retrieval contracts | Split mixed pages, long sentence and Unicode, metadata preservation, inject known dense and sparse ranks, tie-break by stable ID, floor boundary, unique backfill, missing evidence and rewrite counters. | Exact order and limits. Assert source IDs and text survive index round-trip. |
| API and lifecycle | TestClient using isolated sessions, synthetic two-owner courses, mocked OAuth, concurrent retries with barriers, cancellation during OCR and generation, duplicate dispatch, partial commit, purge and stale-version publication. | 100% ownership and atomicity cases pass. No sleep-driven races. |
| Agent and SSE | Fake planner DAG, invalid actions, no evidence, ambiguous history, conflicting sources, stale claims, revision failure, budget exhaustion, fragmented UTF-8, EOF before done and duplicate tabs. | Every route terminates. One committed terminal result at most. |
| PostgreSQL integration | Disposable pgvector/pg16 service pinned by digest, new and pre-change snapshots, constraints and orphan repair, filtered HNSW vs exact, FTS and query plans. Restart saver between nodes, test pool pressure and crash after publication. | 1–4 min target. Validate SQL semantics separately from SQLite. |
| Storage | Fake adapter covers legacy, Blob and local fallback, checksum failure, missing file, lost ACK, delete and re-delivery. Add Azurite for queue visibility, receipts and ETags. Staging validates RBAC and job scaling. | 1–3 min integration target. No production storage writes. |
| Frontend | Vitest with Testing Library, jsdom, fake timers and mocked fetch/XHR/ReadableStream. Auth hydration, upload progress, adaptive polling, stream status, abort, replaced answer, citation drawer race, quiz and plan validation. | Lint, tsc, component tests and build all pass. Aim 2–5 min including build. |
| Browser | Limited Playwright Chromium smoke for login→upload→chat→source, interrupted generation→retry, quiz→plan, mobile and dark mode. Serve a fixed local API stub. | Run on release and changes to critical UI. 2–5 min target. |
| Real models | Explicit offline cache and fixture set for OCR, BGE and cross-encoder. Separate opt-in provider job with approved free quota and redacted synthetic cases. | Record model revisions, time, memory and metrics. Skip with explicit reason if entitlement absent. |

Split dependency groups into lightweight web/test, ML and cloud. Inject deterministic adapters behind existing functions. No global patched provider calls during import. Each test resets settings, user state, DB, limiter and clock. Avoid relying on SQLite rollback for multi-session integration. Use a fresh database per worker. Keep frontend component tests user-facing. Reserve browser automation for behavior the DOM mocks cannot prove.

## 14. Evaluation design

### Measured baseline and its scope

**Historical results**, previously reproduced locally over the bundled 86 questions, 18 documents and k=3. Preserve this table under a named legacy suite with corpus hashes. [Harness](backend/app/eval/run_eval.py) · [Labels](backend/app/eval/dataset.json)

| Words | Rerank | Hit@3 | Legacy recall@3 | Legacy precision@3 | MRR@3 |
|---:|---|---:|---:|---:|---:|
| 120 | Off | .872 | .607 | .415 | .734 |
| 120 | On | .988 | .711 | .492 | .959 |
| 220 | Off | .919 | .919 | .306 | .731 |
| 220 | On | .977 | .977 | .326 | .917 |

The harness builds one synthetic page per file, takes exact normalized dot products, optionally reranks and selects diverse results. It omits production SQL/ANN, sparse fusion, score filtering, conversational routing, repair and the verifier. Labels identify a file. Recall divides correct-file chunk count by min(3, file chunk count). MRR is truncated at three. The LLM judge uses the first five examples and treats a correct refusal as faithful. No live judge was called here.

**Measured in this review.** The 120-word index contains 37 chunks and the 220-word index 18. Each 220-word document has exactly one chunk, making legacy recall equal hit rate by construction. Both corpora fit entirely inside 40 candidates. Reranking can examine all chunks even if first-stage ordering is poor. This explains why a strong MRR here gives little information about candidate recall on larger courses.

| New offline diagnostic | Hits in 3 | MRR@3 | Hits in 5 | Empty | Search p50 / p95 |
|---|---:|---:|---:|---:|---:|
| 220 words | 84/86 | .917 | 86/86 | 0 | 1.09 / 1.86 s |
| 120 words | 85/86 | .959 | 86/86 | 0 | 1.32 / 1.83 s |

Method for reproduction. Build each index with `build_index`, supply its rows to `hybrid.get_chunks` and an exact matrix dot-product adapter to `hybrid.vector_search`, select SQLite/BM25 mode, call `retrieve` for each labeled question with production defaults, then score file rank at 3 and 5. Real cached embedding and cross-encoder models, local Windows CPU, two OpenMP threads, single pass, no DB I/O, network, router, retry, generation or judge. Times exclude index construction and include possible concurrent local work. These samples cannot establish Azure latency or a hybrid lift. Keep 220/40 as the control until page-level data, truncation and cost are evaluated.

### Controlled comparison

1. **A, historical dense.** Preserve existing unreranked and reranked rows. Also run exact dense with the same new labels and downstream generation as B–D.
2. **B, current hybrid.** Freeze production SQL FTS/RRF, ANN, reranker, −8 floor, diversity and rewrite policy. Use only synthetic isolated PostgreSQL. For generative comparison, apply the same provider compatibility change to every arm and document the deviation from the historical app.
3. **C, improved deterministic.** Token-safe indexing, bounded contextual rules, calibrated floor, validated citations, corrected verifier, deterministic facet splitting. Measure changes one at a time.
4. **D, selective graph.** Same index and generation settings as C. Enable planner, second hop and recovery separately. Direct turns should match C. Compare a deterministic multi-search control with the same evidence and model budget to isolate the benefit of the orchestration framework.

Create an independent development set for thresholds. Freeze a proposed **180-case holdout** across unseen courses, with more than 40 distractor chunks in each substantial course. Allocate 30 single facts, 20 multi-document comparisons, 20 compound requests, 20 dependent hops, 10 follow-ups, 10 exam questions, 15 unanswerable, 10 ambiguous, 10 conflicting, 10 partial-evidence, 10 untrusted-instruction and 15 personalized tool workflows. Annotate required claims, page spans, alternative valid evidence sets, expected actions, refusal/clarification and forbidden assertions. Tag OCR, formulas, bilingual terms and page boundaries across strata. Two reviewers adjudicate disputed cases. Keep near-duplicate questions and papers together by course. Holdout changes require a version bump.

Fix dataset, selected model, prompts except explicit treatments, generation parameters, candidate budgets, top-k, context, CPU allocation, concurrency and timeouts. Run paired cases in shuffled arm order. Record cold and warm strata separately, repeats for stochastic calls, failures in denominators and paired 95% bootstrap intervals by course. If evidence is inconclusive, keep C. Spread any approved live trials across quota windows and keep routine CI deterministic. A second independent judge or blinded humans should check contentious claims. Report judge disagreement and abstentions.

- **Retrieval, deterministic.** Hit@k = queries with any relevant span / answerable queries. Recall@k = unique relevant spans recovered / required spans. Precision@k = relevant retrieved slots / k with shortfall reported. MRR@k averages reciprocal first relevant rank, zero for misses. nDCG@k uses graded adjudicated importance and ideal ordering where available. Report candidate recall at 40, top 3 and top 5, and exact vs ANN overlap.
- **Grounding.** Coverage = supported required facets / required facets. Claim correctness uses a blinded reference rubric. Faithfulness = supported factual claims / inspectable claims. Citation precision counts supporting claim–source pairs over cited pairs. Recall counts supported cited factual claims over claims requiring support. Validate source existence, page, version and tag separately. Empty outputs accrue task failure. Score valid refusals independently.
- **Behavior.** Record correct answer, partial, clarify and refusal confusion matrix, false refusals, valid tool sets, complete dependent task success and all required outputs within budget. Include average transitions, repair fraction, retries per query, cancelled and failed runs.
- **Systems.** Measure from browser submit to first content token, excluding status frames, and to committed terminal event. Report median and p95, timeouts, CPU peak, total prompt and completion tokens, calls and amplification D/C. Track (all marginal service charges including failed attempts) / successful tasks and separate list-price equivalent for free allowances.

**Experiments.** Sweep 120/220 and token-aware packing, overlap, prefix, dense vs sparse vs RRF, 12/24/40 candidates, reranker on/off, threshold, diversity and contextualization. Calibrate on development negatives. For filtered HNSW test representative small and large KBs with EXPLAIN ANALYZE on isolated data. Evaluate exact filtered scans for small KBs and iterative scans when server extension ≥0.8 supports them. Separate missing index, version mismatch and fallback. Add graph ablations for planner, dependency, evidence grader, repair and verifier cost. [pgvector](https://github.com/pgvector/pgvector#iterative-index-scans)

**Publication.** Generate a sanitized, versioned JSON artifact keyed by commit, dataset digest, retrieval adapter, tokenizer/model revision, prompt hash, thresholds, run environment, k, sample support, date and confidence intervals. CI verifies schema and provenance. Promote only reviewed summaries to frontend data. The benchmark page imports that artifact, shows historical and current panels, labels missing judge data “unmeasured” and links methodology. Remove manually combined headline scores from different configurations.

## 15. Azure sizing and Docker optimization

**Measured one-process Windows smoke.** Offline Python import with both cached models reached 441 MiB working set, 443 MiB peak. One embedding and 40 synthetic 220-word rerank pairs reached 736 MiB, 761 MiB peak. OCR of the first notes fixture page yielded 95 whitespace-separated words, 834 MiB current and **1,262 MiB peak**. Elapsed from before import was 12.2, 15.2 and 22.7 seconds respectively. Windows process counters under local load exclude Linux image pulls, production ASGI lifespan, live requests and concurrent decoding. They are a sizing clue only.

The models contained 33,360,000 and 22,713,601 parameters. Float32 weights alone imply about 127 and 87 MiB. For a planning envelope allow 0.4–0.9 GiB for Python, application and shared native libraries, 0.21 GiB weights, 0.3–0.9 GiB for tokenizer, PyTorch and activations, 0.2–0.6 GiB for OCR/ONNX, 0.15–0.55 GiB for one decoded page and copies, and 0.15–0.4 GiB for I/O, DB and request buffers. These estimates overlap and should be measured per process role. Loading only needed models and limiting concurrency reduces the peak.

| Supported Consumption size | Active cost per hour after grants, Central India | Decision |
|---|---:|---|
| 1 vCPU / 2 GiB | $0.108 | Trial API only after measuring isolated retrieval, or small reconciliation task at a smaller supported pair. Little margin for decoded scans. |
| 2 vCPU / 4 GiB | $0.216 | Start API and event job here. One Uvicorn process, one inference slot, one document per job. |
| 3 vCPU / 6 GiB | $0.324 | Temporary job-only option if measured page batches exceed gate after tuning. |
| 4 vCPU / 8 GiB | $0.432 | Highest listed regular Consumption pair. Requires a revised operating budget. |

Use a Consumption-only configuration, API min 0, max 1, HTTP concurrency target 2. Enforce application-level admission because scaling thresholds cannot constrain concurrency alone. Two active streams maximum initially, one model forward at a time, four queued requests for ≤2 seconds, otherwise 429 with retry guidance. Start with two Torch intra-op threads, one inter-op thread, cap ONNX/OpenCV threads. Initialize each provider once per process under lock. Do not load reranker in ingestion or OCR in the API unless required. Drain new requests on shutdown, stop accepting work, checkpoint or release leases, close provider connections and give the running revision time to finish. [Supported pairs](https://learn.microsoft.com/en-us/azure/container-apps/containers) · [Scaling](https://learn.microsoft.com/en-us/azure/container-apps/scale-app)

**Container design.** Keep Python 3.11 slim initially, pin base digest, build CPU-only Torch from its official wheel channel separately, lock transitive packages with hashes, install runtime OpenCV libraries and validate import. Copy requirements before application for caching. Explicit allowlist for context. Use non-root process, writable bounded scratch, immutable caches, no credentials in layers, exec-form process with signal forwarding. Test model loading with network disabled. Existing Docker comments about Chroma and startup downloads become obsolete. [PyTorch](https://pytorch.org/get-started/locally/)

| Weight delivery | Effect | Decision |
|---|---|---|
| Pinned baked layers | Larger pulls, cache reuse by digest, deterministic offline startup | Default if model distribution licenses and image visibility allow. Store revision and hashes, include OCR assets |
| Download per cold start | Smaller image, dependency on model service, repeated transfer and variability | Development fallback only |
| External persistent cache | Reuses weights, adds access, mount, network and storage costs | Consider only after pull measurements justify complexity |

**Probe proposal.** HTTP startup on /startup every 5 s, 30 failures. Liveness /health every 30 s, three failures, local process check only. Readiness /ready every 5 s reports initialized models and recent bounded DB readiness from a cached check. Avoid DB reads on every probe or remote LLM calls. Back off when dependency is down. Use proper job exit codes and execution timeout. Platform timeout is 240 s. Apply a stricter 75 s server deadline and independently validate cold-start time. [Probes](https://learn.microsoft.com/en-us/azure/container-apps/health-probes) · [Ingress](https://learn.microsoft.com/en-us/azure/container-apps/ingress-overview)

**Load protocol.** Record compressed image, pulls, boot, warmup, Neon wake, first content and completion at 1/2/4/8 clients. Use ≥20 true zero-to-one starts, ≥100 warm requests per principal load, largest allowed scan and overlapping preview plus ingestion, synthetic provider stream, restart mid-task and 30-minute soak. Inspect cgroup memory peak, CPU throttling, pool waits and queue delay. Aim <75% peak memory in steady load, <85% worst case, no OOM, successful replay and no lease starvation. Cap cost before tests. Compare with the old backend on identical requests. Azure may trade model download latency for container pull and database wake latency.

## 16. Azure budget

**Verified public inputs on 16 December 2026.** Azure for Students advertises $100 for 12 months, annual student revalidation, and a mix of permanent monthly and new-customer-only benefits. The offer requires age 18+, full-time enrollment at an eligible degree-granting institution and academic verification. Assume the reported account starts with $100. Confirm balance, expiry, offer, allowed locations, provider registration, quota for concurrent API/job cores, deployment-role rights and free-service meters in the subscription before provisioning. Public lists cannot verify that account. Credits run out independently of a budget alert. The student subscription can be disabled at exhaustion. Keep spending protection and avoid automatic upgrades. [Student benefits](https://azure.microsoft.com/en-us/free/students/) · [Terms](https://azure.microsoft.com/en-us/pricing/offers/ms-azr-0170p/) · [Quotas](https://learn.microsoft.com/en-us/azure/container-apps/quotas) · [Budget behavior](https://learn.microsoft.com/en-us/azure/cost-management-billing/costs/tutorial-acm-create-budgets)

**Region.** Pilot Central India for the student’s browser, colocated Blob and queue. Test Southeast Asia (Singapore) if Neon already resides there or policy restricts Central India. Microsoft public meters show $0.000034/vCPU-s and $0.000004/GiB-s in Southeast Asia, $0.3024 per full active hour after grants. At 35 hours, compute would be $3.024 versus $2.16 in Central India. Reprice storage there. Compare browser RTT from India, cold/warm Neon read and write p95, three sequential SQL round trips and Groq TTFT before selecting. No regional timings or permitted-region list were measured. A 50 ms extra DB round-trip would add about 150 ms to three sequential queries. [Neon locations](https://neon.com/docs/introduction/regions) · [Azure retail API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices)

**Table F · base case.** USD retail estimates before tax or account discounts. Queried Microsoft’s unauthenticated Retail Prices API for `armRegionName eq 'centralindia'` and Consumption meters. Filter by product and SKU and inspect tierMinimumUnits. No introductory Blob, registry or database discount is assumed. In this table regular usage is 32 API hours plus 3 job-equivalent hours. Dollar totals use unrounded inputs.

| Service / meter | Monthly grant assumed and regular usage | Month | Year | Control |
|---|---|---:|---:|---|
| ACA Standard active CPU at $0.000024/s | 180,000 vCPU-s, use 252,000 | $1.728 | $20.736 | Count starts, scaled time and jobs together |
| ACA Standard active memory at $0.000003/GiB-s | 360,000 GiB-s, use 504,000 | $0.432 | $5.184 | Enforce one inference slot |
| HTTP $0.40/million above grant | 2M requests, use 30,000 | $0 | $0 | No idle landing ping |
| Storage General Block Blob v2, Hot LRS | 3 GB-month at $0.02, 1k writes at $0.055/10k, 10k reads at $0.0044/10k | $0.0699 | $0.8388 | Include retained versions and backup bytes in GB, count list/create as writes |
| Queues v2 LRS | 90k ops at $0.004/10k, 0.001 GB at $0.045/GB | $0.0360 | $0.4325 | Include polling and receipt updates |
| Internet egress, Microsoft network | First 100 GB, use 4 GB. Next regional tier $0.12/GB | $0 | $0 | Include preview images, remote DB writes and Groq prompts |
| Analytics Logs ingestion | First 5 GB eligible tier per billing account, use 0.2 GB. Next $3.22/GB | $0 | $0 | No exports or extended retention |
| GHCR, CI, Vercel, Neon, Groq | Separate free/eligible plans within caps only | $0 | $0 | No paid fallback. Throttle or suspend exhausted features |
| **Regular estimate** | **35 total equivalent hours** | **$2.27** | **$27.19** | **$72.81 projected unused credit** |

[ACA billing](https://learn.microsoft.com/en-us/azure/container-apps/billing) · [Azure price meters](https://prices.azure.com/api/retail/prices) · [Blob cost method](https://learn.microsoft.com/en-us/azure/storage/blobs/blob-storage-estimate-costs) · [Queue pricing](https://azure.microsoft.com/en-us/pricing/details/storage/queues/) · [Network](https://azure.microsoft.com/en-us/pricing/details/bandwidth/) · [Monitoring](https://azure.microsoft.com/en-us/pricing/details/monitor/)

```text
C = sum of allocated active vCPU-seconds for all apps, jobs and revisions
M = sum of allocated active GiB-seconds for the same resources
Compute = 0.000024 × max(C − available CPU grant, 0)
        + 0.000003 × max(M − available memory grant, 0)
At 2/4 with grants intact = 0.216 × max(combined hours − 25, 0)
Requests = 0.40 × max(request count − remaining grant, 0) / 1,000,000
Storage = .02 × GB + .055 × writes/10000 + .0044 × reads/10000
          + .004 × queue operations/10000 + .045 × queue GB
Add .12 × excess internet GB and 3.22 × excess eligible log GB in first paid tiers.
```

With min 0, running replicas above minimum accrue active charges, including startup and time awaiting scale-in. Job executions add their own active time. For mixed sizes normalize a 0.25/0.5 job to one eighth of a 2/4 hour. Grants are subscription-wide. If already consumed elsewhere, 35 hours alone cost $7.56 before requests, storage or logs. Disable other idle apps or retarget 20 hours. [Consumption rates](https://azure.microsoft.com/en-us/pricing/details/container-apps/)

| Monthly scenario | API + job h | HTTP | Blob GB, writes/reads | Queue ops | Egress / log GB | Month | 12-month demand | Credit left or excess |
|---|---:|---:|---|---:|---|---:|---:|---:|
| Idle, app asleep, queue enabled | 0 + 0 | 0 | 0.5, 0/0 | 86,400 | 0 / 0 | $0.04 | $0.54 | $99.46 left |
| Interview and personal demo | 10 + 1 | 5k | 1, 200/1k | 87k | 0.5 / 0.05 | $0.06 | $0.68 | $99.32 left |
| Regular student use | 32 + 3 | 30k | 3, 1k/10k | 90k | 4 / 0.2 | $2.27 | $27.19 | $72.81 left |
| Moderate, overlapping users | 55 + 8 | 150k | 8, 5k/50k | 100k | 18 / 1 | $8.46 | $101.49 | $1.49 over |
| Uncontrolled spike | 200 + 30 | 2.5M | 20, 50k/500k | 250k | 120 / 7 | $54.32 | $651.78 | $551.78 over |

Scenarios are sensitivity estimates, including two stress cases above proposed quotas. Idle assumes maintenance suspended or absorbed in unused grants. A 30-second poll over 30 days gives 86,400 checks if each costs one operation. Example regular month assumes 120 isolated 16-minute active windows including startup and cooldown and about 90 two-minute job equivalents including reconciliation. HTTP totals include status polling and static API requests. Moderate assumes 220 windows of 15 minutes with 2–4 overlapping users, spike 400 windows of 30 minutes. Annual rows repeat each month with stable average storage. Actual billed credit stops at subscription limits. A single spike plus 11 regular months would demand **$79.24**, leaving about **$20.76** before testing expenses. Do not rely on this margin.

**External service gates**

- **Neon.** Current public Free listing gives 100 CU-hours/month, 1 GB storage and 5 GB egress per project. Verify actual plan, history window and region. A hypothetical 0.25 CU active for 120 hours uses 30 CU-hours. Keep under 70 CU-hours, 700 MB including HNSW and checkpoints and 3.5 GB outbound. At 40 candidates returning full vectors, an avoidable 40 × 384 × 4 ≈ 60 KiB of raw vector values per dense search crosses the DB boundary before text and protocol overhead. Project only needed columns. Avoid idle DB polling. Check managed restore window and test encrypted exports. [Pricing](https://neon.com/pricing) · [History](https://neon.com/docs/postgres/backup-restore/history-window)
- **Flexible Server.** Central India B1ms at $0.0245/hour × 730 + 32 GiB at $0.131 ≈ **$22.08/month, $264.92/year** before extras. Excess LRS backup meter $0.095/GiB-month. Student page lists a possible 12-month 750-hour B1ms, 32 GB storage and 32 GB backup offer for eligible new users. Verify exact meters. Azure supports pgvector after enablement. Confirm extension version, HNSW, GIN, pool and saver tests. A future move requires backup, restore, row and vector counts, brief write freeze or replication, endpoint switch and rollback synchronization. Retain Neon to avoid the renewal cliff. [PostgreSQL pricing](https://azure.microsoft.com/en-us/pricing/details/postgresql/flexible-server/) · [Extension](https://learn.microsoft.com/en-us/azure/postgresql/extensions/how-to-use-pgvector) · [Student offers](https://azure.microsoft.com/en-us/free/students/)
- **Registry and CI.** ACR Basic $0.1666/day ≈ $60.81/year. Verify any 12-month Standard offer separately. GHCR currently waives container image storage and bandwidth. Prefer private image and narrow pull credential unless public distribution is approved. Count cross-cloud pulls and startup. Example 2 GB image × 20 uncached pulls = 40 GB inbound Azure traffic. Check registry rules monthly. GitHub Free lists $12 monthly included Actions compute and 500 MB artifact storage, with standard hosted public-runner rules separate. Example 20 PRs × 10 billed minutes and four 15-minute releases need 260 runner-minutes at the applicable rate. Cap spending at zero beyond allowance and retain small test artifacts briefly. [ACR](https://azure.microsoft.com/en-us/pricing/details/container-registry/) · [Packages](https://docs.github.com/en/billing/concepts/product-billing/github-packages) · [Actions allowance](https://docs.github.com/en/billing/reference/product-usage-included)
- **Groq and Vercel.** Published Groq limits for the proposed OSS models show 10 RPM, 100 requests/day, 8k TPM and 200k tokens/day, subject to organization settings. At two calls and 3,000 total tokens per answered turn, 40 turns/day use 80 requests and 120k tokens. A six-call complex path allows at most 16 such turns/day by calls alone. Reserve 20% for errors, verification and study tools. Check remaining limits before admission. A 7,200-token turn can occupy nearly an entire minute. Degrade to excerpts, never silent paid fallback. Vercel Hobby depends on personal, noncommercial eligibility and limits. Review terms before broader rollout. [Groq limits](https://console.groq.com/docs/rate-limits) · [Vercel](https://vercel.com/docs/plans/hobby) · [Fair use](https://vercel.com/docs/limits/fair-use-guidelines)

**Budget controls.** Allocate $60 recurring, $20 release/testing and $20 contingency. Set $5 monthly actual and forecast alerts at 50/80/100%, and track cumulative credit at $40/$60/$75/$80 through the offer’s actual term. Alerts notify, enforcement belongs in runtime and operations. At 40 combined hours reduce demo creation, at 45 hours pause new OCR/bulk jobs and suppress optional inference, at 47 hours or $5 estimated freeze nonessential traffic. At 45 h compute is $4.32 plus about $0.11 regular storage. Tally grants and spend daily using platform measurements, including rollouts. For critical overrun switch frontend to maintenance, stop jobs and deactivate serving revisions. Rejecting requests alone can keep compute active. Preserve private storage and data export. Reconcile delayed billing before restart.

**Reduced-cost and exit plan.** Cap combined runtime at 20 h, 1 GB originals and owner-only demo access if grants are limited. Assuming no compute grants, 20 h costs $4.32 before other meters. Disable visitor-based wakeups, public demos and scheduled workloads when unused. At 60 and 30 days to expiry check renewal eligibility. If unrenewed, export and verify Blob originals, manifests and SQL backup before disablement. Rehearse local Docker and SQLite for fresh local projects or retain existing Neon with its quotas. Use a tested local file adapter, restore PostgreSQL for existing courses and retire cloud resources only after approval. No automatic paid conversion.

## 17. CI/CD and infrastructure management

```mermaid
flowchart TD
    PR[Pull request] --> CI[Fast tests lint types build]
    PR --> PG[Isolated Postgres and storage tests]
    CI --> Gate{Required checks pass}
    PG --> Gate
    Gate -->|No| Block[Block merge and retain artifacts]
    Gate -->|Yes| Main[Protected main or release tag]
    Main --> Image[Build once and publish GHCR digest]
    Image --> Stage[OIDC staging and expand migrations]
    Stage --> Smoke[Fixture tests and resource gates]
    Smoke -->|Fail| Halt[Keep current production]
    Smoke -->|Pass| Release[Protected release approval]
    Release --> Prod[Production migration lock and new revision]
    Prod --> Canary[Smoke then controlled traffic]
    Canary -->|Fail| Restore[Return traffic and job to previous digest]
    Canary -->|Pass| Promote[Promote and observe]
```

- **ci.yml.** Run on PR and protected branch pushes with read-only repo access. Cancel superseded PR runs. Parallel fast backend, isolated PostgreSQL, frontend and changed-container builds. Always run the aggregate required status even with path filters. Cache wheels by OS/Python/lock, npm cache by lock and BuildKit layers by digest. Keep untrusted caches separate from publishing. Run full browser and Docker smoke on release candidates. Store JUnit, sanitized evaluation summaries and image size for seven days. Target 5–10 min wall-clock after caching. Heavy ML replays are manual or scheduled within free compute. CI deployment is blocked by failed tests, empty collection, missing provenance or invalid image.
- **deploy-azure.yml.** Trigger only for a trusted SHA after CI or an approved manual release. Separate build, stage and production identities. Read source, use package write only for publication and `id-token: write` only for Azure login. Restrict federated subject to this repository and protected environment, scope role to app revision/job updates. Use separate provisioning identity for infrastructure and role assignments. Pin actions to reviewed SHAs. Publish immutable SHA tag and deploy its digest. Verify image provenance and offline import. No production secrets in PR jobs. [GitHub OIDC](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-azure)
- **Staging.** Separate DB and container names with synthetic uploads, independent OAuth callback and restricted origins. Run one migration job per environment using a direct DB connection and advisory lock. Test both revisions on expanded schema. Prior to a production schema change verify restore and rollback build. Queue consumers accept current and prior message schemas or use separate queues. Drain an incompatible consumer before replacement.
- **Cutover.** ACA revision weights apply within ACA. For the first HF→Azure switch, test a Vercel preview built against staging, then an allowlisted pilot deployment built against Azure. Register both exact Google callbacks temporarily, bind redirects to the correct frontend, verify cookie and CORS behavior, drain HF writes and disable old startup recovery. Promote Vercel build with Azure origin. Keep an HF-compatible storage-aware revision for the rollback window. Later ACA releases use labeled revision tests followed by 10%→50%→100% or an explicit small cohort when traffic is too low for percentage statistics. Gather at least 20 synthetic smoke requests per step. On isolation, data-integrity or stream failures revert traffic immediately. Revert job digest separately, reconcile queued work and preserve expanded schema. [Traffic splitting](https://learn.microsoft.com/en-us/azure/container-apps/traffic-splitting) · [Next build variables](https://nextjs.org/docs/app/guides/environment-variables)
- **Bicep.** A small environment module plus API/job/storage/identity modules captures location, quotas, scale rules, probes, storage access and cost tags. Parameters reference secret names. Run validation and what-if before later provisioning. Avoid embedding service credentials in outputs. Keep production deploy concurrency one, never cancel a running migration. [Bicep overview](https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/overview)

## 18. Security, privacy and operational reliability

**Identity.** Require a high-entropy signing key in all hosted modes, including hosted SQLite, fail on missing or sample values and keep short overlap for deliberate rotations. For suspected compromise invalidate previous sessions. Add issuer, audience, expiry and revocable session version. Use an explicit server-side session record or version bump on logout/password change. Validate password policy consistently on register and change, account for bcrypt byte limits and rate-limit credential operations. Enforce unique normalized identity with a transactional conflict response.

For Vercel and the ACA domain, start with short-lived in-memory access tokens and a single-use browser-bound authorization exchange. Use a random state record with 5-minute expiry, PKCE S256, exact callback and redirect allowlist, verified issuer/audience/expiry/nonce and provider subject. Bind the initiating browser using a server cookie during OAuth and a client verifier for the final one-use code exchange. Link an existing account only with verified identity and explicit ownership proof. Return the application exchange code with ≤60 s lifetime, immediately clean the callback URL, redact it in logs. No bearer in redirect URLs. For persistent refresh, prefer a same-site auth endpoint or same-origin server proxy, Secure HttpOnly host-only cookie, rotate on use, validate origin and enforce CSRF on mutations. Prove cross-site browser support before depending on cookies. During rollout respect existing bearer clients within a short migration window, then revoke legacy sessions. [OAuth BCP](https://www.rfc-editor.org/rfc/rfc9700.html) · [Google OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect)

**Tenant boundaries.** One reusable owner dependency supplies an immutable scope. Apply it to every read, generated artifact, preview, job claim, checkpoint and replay. Filter by authorized KB and active version inside both search legs, recheck when serving cached data and before final commit. Return consistent 404 for invisible rows. Rate-limit by user, cost class and trusted ingress with database-backed atomic windows for shared expensive calls. Use socket identity unless the actual hosting proxy chain is verified. Reserve organization budgets transactionally before model work. Restrict browser origins to the production frontend and named previews, credentials only when needed. Cache insights by scope, course version and model/prompt version. Never cache another user’s progress.

**Content.** Validate accepted file type by signature plus parser, limit expanded dimensions and handle malformed inputs in a constrained process. Keep data private. Render sanitized Markdown with controlled links and no arbitrary HTML or remote embeds. Treat filenames, OCR, previous messages, planner arguments and tool results as untrusted. Separate data from instructions and enforce fixed server capabilities. Send Groq only required spans and minimal history. Validate the model’s tags against a per-turn map and verify support for each claim. Preserve independently attributable conflicting evidence and state the conflict. [OWASP uploads](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html) · [OWASP LLM guidance](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)

**Secrets.** Use separate managed identities for API, job and repair. Scope the API to the private document container plus queue send, ingestion to Blob read and queue processing, scaler to required queue metadata, cleanup to scoped deletion. Avoid account keys. Use narrow DB roles, separate migration privileges and TLS certificate validation. Use ACA secret references for Neon, signing, provider, OAuth and private GHCR pull credentials. Rotate under a new revision and test old revision rollback. Adopt Key Vault if shared rotation or auditing merits the extra calls. Local development uses ignored configuration and an explicit development identity or local adapters. [Managed identities](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity) · [Blob authorization](https://learn.microsoft.com/en-us/azure/storage/blobs/authorize-access-azure-active-directory) · [Queue authorization](https://learn.microsoft.com/en-us/azure/storage/queues/authorize-access-azure-active-directory) · [Secret lifecycle](https://learn.microsoft.com/en-us/azure/container-apps/manage-secrets)

**Observability.** Emit one structured run summary and sampled stage spans with opaque run/request IDs, revision, route, status, duration and bounded counts. Aggregate request rate, p50/p95, TTFT, embedding, search, reranking, grade and graph times, candidates/floor/duplicates, tool calls, model calls/tokens, provider and verifier outcomes, refusal and retry rates, OCR time, queue age, failed jobs, DB waits, CPU, working set, starts, SSE aborts and estimated spend per successful turn. Exclude prompts, raw queries, filenames, student names, IDs as metric labels, document contents, credentials and raw upstream errors. Redact before transport. Start with 5% success traces and sanitized aggregate errors, throttle repeat failures and limit retained detail to seven days where configurable. Choose console JSON plus platform metrics. Azure Monitor adds central search within budget, Application Insights adds request correlation at ingestion cost, OpenTelemetry adds portability with exporter overhead, LangSmith adds a separate trace destination and disclosure review. Defer extra exporters.

| Incident | Fail safely, recover and verify |
|---|---|
| Groq 429, timeout, unsupported model | Respect Retry-After, close stream and release reservations. Offer cited retrieval extracts and stored answers. Check model metadata and run a permitted canary before reenabling. |
| DB unavailable | Fail closed for identity and reads. No speculative completion. Short bounded retries, inspect pool, verify connection and reconcile run ID before reinvoking. |
| OCR failure or corrupt upload | Preserve valid pages with clear coverage or fail the document. Display a safe reason and retry option. Review quarantine metadata without file content. |
| Replica dies or SSE cuts off | Expire lease, redeliver or resume by run ID. Compare generation and version before publication. Assert one visible message and no leaked lease. |
| Blob interruption | Continue search over authorized existing chunks. Show snippet when preview is unavailable. Use verified legacy bytes where allowed. Pause new publication until checksum succeeds. |
| Bad release | Restore compatible digest, job and frontend. Halt destructive cleanup. Verify identity, counters, preview and full chat round-trip. |
| Approaching credit exhaustion | Stop optional jobs and inference, close traffic before disablement, export data and verify local operation. Keep free external quotas independently monitored. |

## 19. Proposed repository structure and file change map

**Table G.** Future paths only. Each row identifies the smallest ownership boundary for a change. Exact migration revisions are created only during implementation.

| Existing files to adjust | New files or grouping | Intent |
|---|---|---|
| backend/app/{main,config,database,models,schemas,auth,ratelimit}.py | backend/app/dependencies.py, backend/alembic.ini, backend/migrations/ | App factory, shared scope, session lifetime, migrations and constraints |
| B/routers/{auth,models,chat,documents,knowledge_bases,stats,insights,practice,quiz}.py | B/services/{sessions,chat_runs,quota,document_lifecycle,progress}.py | Thin API, consolidate owner checks, attempt aggregation, state changes and purge |
| B/rag/{llm,store,reranker,loader,chunker,hybrid,retriever,query_router,generator,verifier}.py | B/rag/{providers,evidence}.py | Lazy models, typed provider behavior, token-safe ingestion, projection and citation contracts |
| B/rag/{exam_linker,exam_analysis,topic_analysis,practice,quiz,study_plan}.py | B/agent/{state,graph,nodes,tools,budgets,checkpoints}.py | Separate evidence fetch from study generation and bounded graph orchestration |
| B/services/ingest_service.py | B/storage/{base,local,postgres,azure_blob}.py, B/jobs/{worker,dispatch,reconcile,backfill}.py | Shared storage interface, job claim and publish, repair and migration |
| B/eval/run_eval.py and F/app/benchmark/page.tsx | B/eval/{adapters,metrics,report}.py, B/eval/heldout/, F/data/benchmark.json | Reproducible versioned results. Preserve corpus.py and dataset.json as frozen historical inputs |
| backend/requirements.txt, backend/tests/ | backend/requirements-{test,ml,cloud}.txt, tests/{conftest.py,unit,integration,contracts}/ under backend | Separate fast test, integration and image dependencies. Keep fixture generator and PDFs |
| F/lib/{api.ts,auth.tsx,theme.tsx}, F/components/{ChatPanel,MessageBubble,AuthForm,DocumentsPanel,CitationDrawer,ServerWaking}.tsx | F/lib/stream.ts, F/components/RunStatus.tsx, F/tests/, F/e2e/ | Versioned parsing, session UX, cancellation, real status and critical path tests |
| F/app/{page,layout,dashboard/page,profile/page}.tsx, components/{motion,ExamInsightsDialog,StudyInsightsDialog,QuizDialog,StudyPlanDialog,PracticeDialog}.tsx, package files | Vitest and Playwright configs | Address lint and validation without redesign. Keep icons, theme, mobile layout, Markdown and KaTeX |
| Both Dockerfiles, .dockerignore files, docker-compose.yml, root/backend env templates | infra/azure/*.bicep, .github/workflows/{ci,deploy-azure}.yml | Reproducible CPU builds, role-specific startup and safe releases |
| README.md, DEPLOYMENT.md, deploy/huggingface-space-README.md, STUDY_GUIDE.md | Future deployment and restore runbook | Reconcile actual provider, benchmark and cost behavior. Mark StudyMate-BUILD-SPEC.md as historic. Review main.tex claims before portfolio publication |

```text
backend/
  app/
    routers/     services/      rag/        eval/
    agent/       storage/       jobs/
    dependencies.py
  migrations/    tests/{unit,integration,contracts,fixtures}/
frontend/
  app/           components/    lib/        data/
  tests/         e2e/
infra/azure/
.github/workflows/
```

## 20. Six-phase roadmap

Estimates assume one developer, 28–44 focused days plus provider and observation windows. Each phase ships in small reviewable changes. Commands below are **future verification commands** from the named directory, with isolated configuration, installed dependencies and proposed test markers. Never run schema tests against user data.

### Phase 1 · Stabilize the current application · 6–9 days

- **Depends on** the current tree only. Record failing tests first. Sequence independent patches for provider catalog, startup/session defenses, transactional lifecycle, basic verification safety, stream failure handling, lint and CI. Address audit 01–13 at the boundary, including durable SQL ownership before any new infrastructure. Keep one hosted replica until worker recovery passes.
- **Change surface** includes config, auth, routers, sessions, quota, models, storage writes, ingest, verifier, frontend auth/API and lint inventory, CI and Compose. Add pytest, Alembic, explicit HTTP and PostgreSQL dependencies. Expand schema with session version, ingestion generation, job receipts and validated constraints. Preserve document/status response shapes. Add safe auth exchange endpoints and migrate frontend in the same release window.
- **Verify** from backend with `python -m pytest -q -m fast` and `python -m pytest -q -m postgres`. From frontend run `npm run lint`, `npx tsc --noEmit` and `npm run build`. Build both images from clean checkout. Validate two users, stale retries, OAuth mock, invalid verdicts, obsolete model preference and deployment configuration.
- **Done** when CI collects meaningful tests, lint is clean, the corrected catalog works with mocks, secret checks hold, active ingestion survives unrelated startup and no duplicate/stale publication is possible in tested races. Gate actual generation on an authorized free-tier canary. **Risk and rollback** include re-login and legacy row conflicts. Restore compatible app revision, retain additive columns, disable affected auth or generation instead of restoring unsafe behavior. Target no recurring Azure cost.

### Phase 2 · Retrieval reliability and benchmark · 4–6 days

- **Depends on** Phase 1. Update rag core, evidence contract, exam links, eval adapters, benchmark page and telemetry. Fix overlap overflow, preserve source provenance, classify verification results and implement a single checked revision. Add index version and message metadata with legacy parsing. Add optional evaluation-only packages only when justified. Keep token/done compatibility.
- **Verify** `python -m pytest -q -m retrieval`, `python -m app.eval.run_eval --suite historical --offline` and `python -m app.eval.run_eval --suite hybrid --offline` after introducing those flags. Run SQL recall checks and benchmark page artifact tests.
- **Done** when historical metrics are reproducible within tolerance, every changed answer is independently checked or neutral, source pages survive reload and a production baseline is recorded. **Risk and rollback** include index drift. Build shadow versions, revert the active pointer and retain original evaluation artifacts. No recurring Azure cost.

### Phase 3 · Controlled graph foundation · 3–5 days

- **Depends on** stable Phase 2 function contracts. Introduce graph/state/tools/budgets, typed scope and LangGraph. Add SQL chat_runs, active-run constraints, request IDs, cancellation state and feature flags. Existing clients remain on v1. Implement direct service and graph parity on simple cases. Avoid persistent checkpoints initially.
- **Verify** `python -m pytest -q -m "agent or contracts"` and a seeded offline parity replay. Test cycles, unknown tools, duplicate keys, scope changes and all counter ceilings.
- **Done** when direct questions incur zero additional planner calls, every synthetic graph terminates and rollout can be toggled per KB. **Risk and rollback** include hidden provider retries. Disable graph dispatch, stop accepting new graph turns and let in-flight runs finish or expire. No Azure resources needed.

### Phase 4 · Multi-hop, persistence and live experience · 6–9 days

- **Depends on** Phase 3. Implement bounded decomposition, evidence coverage, exam/attempt tools, optional saver and v2 stream. Adjust ChatPanel, MessageBubble, citation drawer and study dialogs. Introduce psycopg3 and saver tables, versioned event fields, guarded run status and cancel endpoints. Start with comparison plus exam lookup. Add personalized plans after validating course data.
- **Verify** `python -m pytest -q -m "agent or resume or stream"`, `python -m app.eval.run_eval --suite paired --offline`, `npm run test` and `npm run test:e2e` in corresponding directories. Perform quota-approved evaluation separately. Test restart after each side effect, conflicting sources and concurrent tabs.
- **Done** when §21 quality, resume, privacy and latency thresholds pass. Keep D experimental if evidence is insufficient. **Risk and rollback** include token bursts and saver growth. Route new requests to C, keep snapshot readers and expire unused state. Cost limited to verified free inference and DB quotas.

### Phase 5 · Azure staging and storage · 6–10 days

- **Depends on** Phase 1 lifecycle and release-quality fallback from Phase 2. Phase 4 can remain disabled. Add Azure storage SDKs, storage adapters, worker, outbox, reconciliation, Docker and Bicep. Expand document metadata, introduce private object storage and job generation. Preserve current upload/status APIs and add coverage fields. Use staging first and separate infrastructure authorization before creating resources.
- **Verify** `az bicep build --file infra/azure/main.bicep`, `docker build -t studymate-api:verify backend`, `python -m pytest -q -m "storage or jobs"` and staged hash, role, scale-to-zero, restart and load checks. Validate reverse reads and old-compatible build. Migrate eligible originals only after staging and cutover safety gates.
- **Done** when every eligible byte record is accounted for, all sampled previews and re-ingestion checks pass, each synthetic failure recovers, measured peak fits and budget forecast holds. **Risk and rollback** include object drift, dual writers and missing entitlements. Stop backfill, roll back read preference, retain verified new blobs. Limit experiments to $12 of the $20 release envelope.

### Phase 6 · Production cutover and validation · 3–5 days plus observation

- **Depends on** staging gates and an approved production release. Complete deploy-azure.yml, OIDC, monitoring, release manifest, Vercel configuration, exact OAuth origins, documentation, benchmark and restore playbook. Deploy compatible expanded schema only. No new API or provider packages expected.
- **Verify** required CI plus `npm run test:e2e`, `python -m pytest -q -m smoke` against synthetic staging, protected rollout, error rates, billing and previous-digest rehearsal. Validate Android-sized and desktop browsers, quota exhaustion and rollback.
- **Done** after 7 days of stable metrics and a tested restoration. Preserve the 14-day byte rollback window and obtain explicit approval for any old-data removal. **Risk and rollback** include stale builds and wrong redirect targets. Restore frontend, API and job together and recheck active versions. Reserve up to $8 additional release spend and keep combined operating target below $5/month.

## 21. Measurable acceptance criteria

**Table E.** Targets set release gates. The new measurements in §14 only support decisions about the bundled dataset.

| Signal | Current evidence | Proposed release threshold and measurement |
|---|---|---|
| Reliability gates | 15 ESLint errors, warning, passing build and tsc, no tracked tests | Zero lint issues and required CI failures. Fast pytest <20 s after installs. Track runner p95 over 10 runs |
| Historical retrieval | 120 reranked .988 hit and .959 MRR, 220 .977 and .917 | Reproduce frozen results within .002 for same revisions. Investigate any changed query ID |
| Production retrieval | SQL path unmeasured | Candidate recall ≥.95 on labeled positives. No >1 percentage point loss in simple hit@3 versus B. Report per course and scan type |
| Multi-hop benefit | Unmeasured | D improves complete complex-task success over C by ≥10 percentage points with paired lower 95% bound above zero, otherwise leave D off by default |
| Grounding and refusal | Malformed verdicts pass, correctness unmeasured | Zero false trust badges on deterministic cases. Human citation precision ≥.95, recall ≥.90, faithfulness ≥.95, valid refusals ≥.90, false refusal ≤.05 on answerable set. Publish sample counts |
| Tool correctness | No typed graph | ≥.95 correct permitted tool sets, zero unauthorized dispatches, 100% termination within counters. Separate task success from reaching END |
| Performance | Local offline search only | Warm simple p95 TTFT ≤5 s and ≤20% slower than C, p95 complete ≤20 s. Complex p95 ≤60 s. Report cold separately and require p95 cold first content ≤90 s. Include failures |
| Cost and calls | Per-turn metering absent | Simple has no extra planner calls. Mean complex tokens ≤2× C and calls within §8. Target ≤$5/month regular Azure, ≤$80 annual planned usage including releases |
| Data and recovery | Separate commits, risk inferred | Zero stale or duplicate publications over 100 forced interleavings. 100% verified file migration or explicit exception manifest. One terminal outcome and successful crash replay |
| Cloud | One local 1,262 MiB peak | No OOM at design load, steady <75%, worst <85%, successful scale-in, queue wake, restore and budget protection |

Evaluate quality bounds on sufficiently sized strata. A 10-case slice is diagnostic. Expand the holdout when an interval spans the release threshold. For safety failures, stop rollout even when aggregate metrics are good.

## 22. Technical interview and portfolio value

The most defensible existing result is the reproducible improvement from 0.734 to 0.959 MRR@3 at 120 words on the 86-query dense benchmark. Explain its small candidate pool and document-level labels. The most valuable future demonstration is a paired case where the student needs two sources and one is missing, with a visible partial answer, verified page citations and bounded cost.

A second demo should interrupt ingestion during publication and replay a delivered job while another user’s documents remain isolated. That demonstrates transaction boundaries, state management, tool authorization and recovery. Show the browser’s stream alongside a redacted timing trace, CI artifact and cost report. This connects full-stack behavior, retrieval, model evaluation, MLOps and cloud operations.

**Future résumé templates, only after evidence exists**

- “Improved complete multi-document task success from [C]% to [D]% on [N] held-out cases at [p95] seconds and [token multiplier]× usage.”
- “Validated [N] document retries and restart interleavings with [observed duplicates], and migrated [count] files with [verified percentage]% hash agreement.”
- “Operated the pilot for [months] at [$ actual/month] for [successful tasks] with [measured cold and warm latency].”

## 23. Final recommended technology stack

Use Next.js 16 / React 19 / TypeScript on Vercel, FastAPI and SQLAlchemy on Python 3.11+, PostgreSQL with pgvector and FTS on Neon, existing BGE/MiniLM and RapidOCR on CPU, the Groq SDK with validated OSS model availability, LangGraph for complex work and PostgresSaver for resumable runs. Deploy one image to ACA Consumption API and finite jobs. Use private Hot LRS originals, Storage Queue wake-ups, managed identities, GHCR, Bicep, GitHub Actions OIDC, pytest, limited Vitest/Playwright and redacted JSON metrics. Keep the existing local SQLite path and a compatible linear controller.

## 24. Deferred features

Defer always-on compute, GPUs, Kubernetes, Redis/Celery/Kafka, a separate vector database, independent agent services, redundant chat memory, unrestricted web tools, generalized write permissions, mandatory approvals for drafting, expensive managed model endpoints and a visual redesign. Reconsider only with evidence such as measured queue backlog, unmet query latency, repeated user demand for saved schedules or a funded production SLA. Defer broad LangSmith/Application Insights export until privacy and cost gates exist. An all-Azure conversion adds little interview value without a measured operational win.

## 25. Official documentation references

Checked 16 December 2026. Public prices and service limits can change. Preserve date, SKU, region, tier, account eligibility and provider/model revisions with each future report. Relevant links also appear alongside decisions above.

- Student eligibility, spending and infrastructure constraints. [Offer](https://azure.microsoft.com/en-us/pricing/offers/ms-azr-0170p/) · [Included products](https://azure.microsoft.com/en-us/free/students/) · [Budgets](https://learn.microsoft.com/en-us/azure/cost-management-billing/costs/tutorial-acm-create-budgets) · [Resource policy](https://learn.microsoft.com/en-us/azure/azure-resource-manager/troubleshooting/error-policy-requestdisallowedbypolicy)
- Regional price reproduction and execution. [Retail API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices) · [ACA pricing](https://azure.microsoft.com/en-us/pricing/details/container-apps/) · [Supported profiles](https://learn.microsoft.com/en-us/azure/container-apps/workload-profiles-overview) · [Jobs](https://learn.microsoft.com/en-us/azure/container-apps/jobs) · [Probes](https://learn.microsoft.com/en-us/azure/container-apps/health-probes) · [Ingress](https://learn.microsoft.com/en-us/azure/container-apps/ingress-overview)
- Storage and operational costs. [Blob billing](https://learn.microsoft.com/en-us/azure/storage/blobs/blob-storage-estimate-costs) · [Queue meters](https://azure.microsoft.com/en-us/pricing/details/storage/queues/) · [Networking](https://azure.microsoft.com/en-us/pricing/details/bandwidth/) · [Monitor](https://azure.microsoft.com/en-us/pricing/details/monitor/) · [Container Registry](https://azure.microsoft.com/en-us/pricing/details/container-registry/) · [Flexible Server](https://azure.microsoft.com/en-us/pricing/details/postgresql/flexible-server/)
- Provider behavior and availability. [Groq deprecations](https://console.groq.com/docs/deprecations) · [Limits](https://console.groq.com/docs/rate-limits) · [Structured outputs](https://console.groq.com/docs/structured-outputs) · [Reasoning controls](https://console.groq.com/docs/reasoning) · [Neon](https://neon.com/pricing) · [Vercel](https://vercel.com/docs/limits/fair-use-guidelines)
- Workflow APIs and package constraints. [StateGraph](https://docs.langchain.com/oss/python/langgraph/graph-api) · [Checkpointing](https://docs.langchain.com/oss/python/langgraph/persistence) · [Stream modes](https://docs.langchain.com/oss/python/langgraph/streaming) · [Postgres saver setup](https://pypi.org/project/langgraph-checkpoint-postgres/) · [Blob SDK](https://pypi.org/project/azure-storage-blob/) · [Identity SDK](https://pypi.org/project/azure-identity/) · [Alembic](https://pypi.org/project/alembic/) · [pytest](https://pypi.org/project/pytest/)
- Deployment and security. [GitHub allowances](https://docs.github.com/en/billing/reference/product-usage-included) · [GHCR access](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry) · [OIDC](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-azure) · [OAuth BCP](https://www.rfc-editor.org/rfc/rfc9700.html) · [Google identity](https://developers.google.com/identity/openid-connect/openid-connect) · [OWASP guidance](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)

## Phase 1 implementation brief

> Implement only Phase 1 of this review on the current StudyMate tree. Preserve existing user edits. Start with offline failing regressions for the retired provider catalog, authentication defaults, invalid verification results and upload/retry/delete races. Introduce lazy injectable models, pytest fixtures, disposable pgvector tests and CI. Make the provider catalog capability-aware, update defaults and model selection together, and handle unsupported or exhausted providers honestly. Fix JWT startup validation, browser-bound OAuth and token exchange, scoped authorization, logging, quotas and explicit session lifetime. Establish additive migrations and transactional document publication with leases and idempotent retries. Protect existing answers on stream failure and regeneration. Resolve frontend lint without suppressions and verify lint, types, production build and tests. Report files, before/after evidence, any unverified checks and rollback steps. Keep cloud provisioning, live data migration, paid inference, deployment and later graph work outside Phase 1.
