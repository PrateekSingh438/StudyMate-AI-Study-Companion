"""Ingress throttling plus atomic account and deployment-wide work budgets."""
import time

from fastapi import HTTPException
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy import case, or_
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
