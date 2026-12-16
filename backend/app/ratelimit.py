"""Ingress throttling plus atomic account and deployment-wide work budgets."""
import time
from uuid import uuid4

from fastapi import HTTPException
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy import case, func, or_, text

from .config import settings
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .database import SessionLocal
from .models import Budget

# Only the ASGI server should interpret proxy headers, from explicitly trusted peers.
limiter = Limiter(key_func=get_remote_address)


def charge(user_id: int, operation="generation", limit=20, shared_limit=100):
    with SessionLocal.begin() as db:
        charge_in(db, user_id, operation, limit, shared_limit)


def charge_in(db, user_id: int, operation="generation", limit=20, shared_limit=100):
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


def reserve_provider(tokens: int, now=None):
    """One anonymous SQL receipt per attempted call, shared by every provider user."""
    with SessionLocal.begin() as db:
        if db.bind.dialect.name == "postgresql":
            db.execute(text("SET LOCAL lock_timeout = '1500ms'"))
            db.execute(text("SELECT pg_advisory_xact_lock(8371203)"))
        stamp = int(time.time() if now is None else now)
        receipts = db.query(Budget).filter(Budget.key.like("provider:%"))
        # First write serializes SQLite admission as well.
        receipts.filter(Budget.window <= stamp - 86400).delete(synchronize_session=False)
        for seconds, calls_cap, tokens_cap in (
            (60, settings.provider_rpm, settings.provider_tpm),
            (86400, settings.provider_rpd, settings.provider_tpd),
        ):
            calls, total = receipts.filter(Budget.window > stamp - seconds).with_entities(
                func.count(Budget.key), func.sum(Budget.used)).one()
            if calls >= calls_cap or (total or 0) + tokens > tokens_cap:
                raise HTTPException(429, "Model budget reached. Try again later.")
        key = "provider:" + uuid4().hex
        db.add(Budget(key=key, window=stamp, used=tokens))
        return key


def settle_provider(key, tokens):
    with SessionLocal.begin() as db:
        db.query(Budget).filter_by(key=key).update({"used": tokens})
