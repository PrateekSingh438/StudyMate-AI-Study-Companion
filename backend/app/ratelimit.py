"""Ingress throttling plus atomic account and deployment-wide work budgets."""
import time
from uuid import uuid4

from fastapi import HTTPException
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy import case, func, or_, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .config import settings
from .cost import allowed
from .database import SessionLocal
from .models import Budget

# Only the ASGI server should interpret proxy headers, from explicitly trusted peers.
limiter = Limiter(key_func=get_remote_address)


def charge(user_id: int, operation="generation", limit=20, shared_limit=100):
    with SessionLocal.begin() as db:
        charge_in(db, user_id, operation, limit, shared_limit)


def charge_in(db, user_id: int, operation="generation", limit=20, shared_limit=100):
    if operation in ("ingest", "demo") and not allowed(operation):
        raise HTTPException(429, "Indexing paused")
    window = int(time.time()) // 60
    insert = pg_insert if db.bind.dialect.name == "postgresql" else sqlite_insert
    for key, cap in (("shared", shared_limit), (str(user_id), limit)):
        row = insert(Budget).values(key=f"{operation}:{key}", window=window, used=1)
        result = db.execute(row.on_conflict_do_update(
            index_elements=[Budget.key],
            set_={"window": window, "used": case((Budget.window < window, 1),
                                                 else_=Budget.used + 1)},
            where=or_(Budget.window < window, Budget.used < cap)))
        if result.rowcount != 1:
            raise HTTPException(429, "Request budget reached. Try again in a minute.")


def _capacity(db, stamp, calls, tokens, admission=False):
    receipts = db.query(Budget).filter(Budget.key.like("provider:%"),
                                       or_(~Budget.key.like("provider:check:%"), Budget.window > stamp - 40))
    for seconds, calls_cap, tokens_cap in (
        (60, settings.provider_rpm, settings.provider_tpm),
        (86400, settings.provider_rpd, settings.provider_tpd),
    ):
        used, total = receipts.filter(Budget.window > stamp - seconds).with_entities(
            func.count(Budget.key), func.sum(Budget.used)).one()
        if admission:
            calls_cap, tokens_cap = calls_cap * 4 // 5, tokens_cap * 4 // 5
        if used + calls > calls_cap or (total or 0) + tokens > tokens_cap:
            raise HTTPException(429, "Model budget reached. Try again in a minute." if seconds == 60
                                else "Daily model budget reached. Try again tomorrow.")


def provider_admission(db):
    # No inference charge for a replay. Never promise capacity based on this
    # snapshot alone. The model boundary makes the serialized reservation.
    _capacity(db, int(time.time()), 1, 1, admission=True)


def release_check(db, run_id):
    db.query(Budget).filter_by(key="provider:check:" + run_id).delete(synchronize_session=False)


def reserve_provider(tokens: int, now=None, *, hold=None, checking=0):
    """One anonymous receipt per attempt, plus an optional next-check reservation."""
    if not allowed("provider"):
        raise HTTPException(429, "Generation paused")
    with SessionLocal.begin() as db:
        if db.bind.dialect.name == "postgresql":
            db.execute(text("SET LOCAL lock_timeout = '1500ms'"))
            db.execute(text("SELECT pg_advisory_xact_lock(8371203)"))
        stamp = int(time.time() if now is None else now)
        # First write serializes SQLite admission as well.
        db.query(Budget).filter(Budget.key.like("provider:%"), Budget.window <= stamp - 86400).delete(
            synchronize_session=False)
        db.query(Budget).filter(Budget.key.like("provider:check:%"), Budget.window <= stamp - 40).delete(
            synchronize_session=False)
        if hold:
            release_check(db, hold)
        _capacity(db, stamp, 1 + int(bool(checking)), tokens + checking)
        if checking:
            db.add(Budget(key="provider:check:" + hold, window=stamp, used=checking))
        key = "provider:" + uuid4().hex
        db.add(Budget(key=key, window=stamp, used=tokens))
        return key


def settle_provider(key, tokens):
    with SessionLocal.begin() as db:
        db.query(Budget).filter_by(key=key).update({"used": tokens})
