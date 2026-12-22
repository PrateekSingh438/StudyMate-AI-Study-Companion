"""StudyMate API lifecycle and error boundaries."""
import logging
import threading
import time
from sqlalchemy import text
from .database import SessionLocal
from .runtime import Admission
from contextlib import asynccontextmanager
from urllib.parse import urlsplit
from starlette.formparsers import MultiPartException
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded
from slowapi import _rate_limit_exceeded_handler
from fastapi.responses import JSONResponse
from .config import settings
from .storage import IntegrityFailure, Unavailable
from .database import init_db
from .rag.llm import ProviderError
from .services.ingest_service import recover
from .services.chat_runs import expire_abandoned

logger = logging.getLogger(__name__)

# Retrieval traces are INFO-level JSON lines on the "rag.trace" logger. Uvicorn
# only configures its own loggers, so give this one a handler explicitly —
# otherwise traces below WARNING are silently dropped. Scoped to the one logger
# so every library's INFO chatter stays off.
_trace_logger = logging.getLogger("rag.trace")
if not _trace_logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s rag.trace %(message)s"))
    _trace_logger.addHandler(_handler)
    _trace_logger.setLevel(logging.INFO)
    _trace_logger.propagate = False

from .ratelimit import limiter
from .routers import auth as auth_router
from .routers import knowledge_bases as kb_router
from .routers import documents as documents_router
from .routers import chat as chat_router
from .routers import practice as practice_router
from .routers import quiz as quiz_router
from .routers import insights as insights_router
from .routers import stats as stats_router
from .routers import models as models_router
from .routers import provider as provider_router


def _check_secret_key():
    from .services.provider_keys import ring
    ring()  # A malformed PROVIDER_KEY_SECRETS stops startup instead of failing on first use.
    key = settings.secret_key.strip()
    if len(key) < 32 or len(set(key)) < 8 or key.lower().startswith(("change-me", "replace-with")):
        raise RuntimeError("Set SECRET_KEY from 32 random bytes before startup")
    if settings.algorithm != "HS256" or not 1 <= settings.access_token_expire_minutes <= 60:
        raise RuntimeError("Use HS256 and an access token lifetime of 1 to 60 minutes")
    if not 1 <= settings.refresh_token_expire_days <= 30:
        raise RuntimeError("Use a refresh token lifetime of 1 to 30 days")
    if settings.google_client_id:
        callback = urlsplit(settings.google_redirect_uri)
        frontend = urlsplit(settings.frontend_url)
        for url in (frontend, callback):
            local = url.hostname in ("localhost", "127.0.0.1") and url.scheme == "http"
            if not url.hostname or (url.scheme != "https" and not local) or url.query or url.fragment:
                raise RuntimeError("Configure secure OAuth origins")
        if (callback.path != "/auth/google/callback" or frontend.path
                or settings.frontend_url not in {s.strip() for s in settings.cors_origins.split(",")}):
            raise RuntimeError("Check Google callback and frontend origin")
    if "*" in settings.cors_origins:
        raise RuntimeError("List explicit frontend origins")


def _maintenance(stop):
    if settings.queue_backend == 'azure':
        return
    while not stop.wait(30):
        try:
            expire_abandoned()
        except Exception:
            logger.warning("Chat lease cleanup deferred")
        try:
            recover()
        except Exception:
            logger.warning("Document recovery deferred")


@asynccontextmanager
async def lifespan(app: FastAPI):
    _check_secret_key()
    from .services.ingest_service import draining
    draining.clear()
    if settings.auto_migrate:
        init_db()
    if settings.warm_models:
        from .rag.providers import embedder, cross_encoder
        embedder()
        cross_encoder()
    app.state.started = True
    app.state.checked = 0
    app.state.db_ok = False
    app.state.probe_lock = threading.Lock()
    stop = threading.Event()
    worker = threading.Thread(target=_maintenance, args=(stop,), daemon=True)
    worker.start()
    try:
        yield
    finally:
        draining.set()
        app.state.started = False
        stop.set()
        worker.join(timeout=2)
        from .rag.llm import close_client
        close_client()
        if not worker.is_alive():
            draining.clear()


class UploadLimit:
    """Reject oversized form bodies even when the transport omits Content-Length."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        if not scope["path"].rstrip("/").endswith("/documents"):
            return await self.app(scope, receive, send)
        remaining = settings.max_upload_mb * 1024 * 1024 + 65536
        size = dict(scope["headers"]).get(b"content-length", b"")
        if size.isdigit() and int(size) > remaining:
            return await JSONResponse({"detail": "File too large"}, 413)(scope, receive, send)

        async def bounded():
            nonlocal remaining
            message = await receive()
            remaining -= len(message.get("body", b""))
            if remaining < 0:
                # Starlette closes partially spooled files for multipart errors.
                raise MultiPartException("File too large")
            return message

        await self.app(scope, bounded, send)


app = FastAPI(title="StudyMate API", version="0.1.0", lifespan=lifespan)

app.add_middleware(UploadLimit)
app.add_middleware(Admission)

# Per-IP rate limiting (see ratelimit.py). Only routes decorated with
# @limiter.limit(...) are throttled; /health and everything else are exempt.
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

_origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router.router)
app.include_router(kb_router.router)
app.include_router(documents_router.router)
app.include_router(chat_router.router)
app.include_router(practice_router.router)
app.include_router(quiz_router.router)
app.include_router(insights_router.router)
app.include_router(stats_router.router)
app.include_router(models_router.router)
app.include_router(provider_router.router)


@app.exception_handler(IntegrityFailure)
@app.exception_handler(Unavailable)
async def storage_error(request, exc):
    return JSONResponse({"detail": "Original temporarily unavailable"}, status_code=503)


@app.exception_handler(ProviderError)
async def unavailable(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


@app.get("/health", tags=["health"])
def health():
    return {"status": "ok"}


@app.get("/startup", tags=["health"])
def startup():
    if not getattr(app.state, "started", False):
        return JSONResponse({"status": "starting"}, 503)
    return {"status": "ok"}


@app.get("/ready", tags=["health"])
def ready():
    if not getattr(app.state, "started", False):
        return JSONResponse({"status": "starting"}, 503)
    with app.state.probe_lock:
        if time.monotonic() >= app.state.checked:
            try:
                with SessionLocal() as db:
                    app.state.db_ok = db.scalar(text("SELECT version_num FROM alembic_version")) == "007_provider_keys"
            except Exception:
                app.state.db_ok = False
            app.state.checked = time.monotonic() + (300 if app.state.db_ok else 30)
    if not app.state.db_ok:
        return JSONResponse({"status": "waiting"}, 503)
    return {"status": "ok"}
