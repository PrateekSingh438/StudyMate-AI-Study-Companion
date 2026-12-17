"""Application settings, loaded from environment / .env file.

All tunables (DB URL, JWT secret, model ids, storage dirs, Groq key) live here so
nothing is hardcoded elsewhere. Secrets come from .env (git-ignored), never code.
"""
import os
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql://postgres:postgres@localhost:5432/studymate"
    checkpoint_url: str = ""
    secret_key: str = ""
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    groq_api_key: str = ""
    # Local safety defaults. Operators may lower them for account-specific limits.
    provider_rpm: int = 10
    provider_rpd: int = 100
    provider_tpm: int = 8000
    provider_tpd: int = 200000
    groq_model: str = "openai/gpt-oss-20b"
    embed_model: str = "BAAI/bge-small-en-v1.5"
    rerank_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    # Reranked hits scoring below this are dropped (ms-marco cross-encoders give
    # clearly-irrelevant pairs ~-10; on-topic pairs sit well above). An empty
    # result then means "answer honestly: not found" without burning an LLM call.
    rerank_score_floor: float = -8.0
    # Retrieval pool sizes. We cast a WIDE net (retrieve_candidates) so the
    # accurate-but-slow cross-encoder has real choices, then compress to the few
    # chunks (retrieve_top_k) that go in the prompt. Reranking is a refinement
    # step, so a bigger candidate pool reliably improves the final ranking; 40 is
    # well within the cross-encoder's latency budget for a chat app.
    retrieve_candidates: int = 40
    retrieve_top_k: int = 5
    # Diversity floor: drop a reranked chunk when its word-overlap (Jaccard) with
    # an already-selected chunk exceeds this, so the top_k carry distinct info
    # instead of restating one passage. Conservative — only near-duplicates go.
    dedup_jaccard: float = 0.8
    # Contextual embeddings (Anthropic-style, lite): prepend a short source
    # descriptor to each chunk before embedding so locally-generic text carries
    # document-level context into the vector. Display/citations use raw text.
    contextual_embeddings: bool = True
    # Agentic self-check: verify each answer's claims against its sources after
    # streaming (one check plus a bounded revision and recheck on failure).
    self_check: bool = True
    upload_dir: str = "./uploads"
    # Upload guards: reject oversized files outright, and cap how many pages get
    # the expensive OCR fallback (all pages also count toward max_pages).
    max_upload_mb: int = 25
    max_pages: int = 300
    max_pixels: int = 12_000_000
    max_text_chars: int = 1_000_000
    max_ocr_pages: int = 100

    # Google OAuth (optional — Google login is enabled only when these are set).
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/auth/google/callback"
    # Where the backend sends the user back to after Google login (frontend origin).
    frontend_url: str = "http://localhost:3000"
    # Comma-separated list of allowed CORS origins for the API.
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # env_file is relative to the process CWD (run uvicorn from backend/).
    # extra="ignore" so stray env vars never break startup.
    model_config = SettingsConfigDict(env_file=os.getenv("STUDYMATE_ENV_FILE", ".env") or None, extra="ignore")


settings = Settings()
