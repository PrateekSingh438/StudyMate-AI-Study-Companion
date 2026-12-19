"""Conservative operator-supplied meters and transactional transfer reservations."""
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import case, or_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .config import settings
from .models import Budget


def estimate(hours, *, grants=False, storage_gb=3, writes=1000, reads=10000,
             queue_ops=90000, requests=30000, egress_gb=4, logs_gb=0):
    compute = .216 * max(0, hours - (25 if grants else 0))
    traffic = .40 * max(0, requests-(2_000_000 if grants else 0)) / 1_000_000
    # East Asia StorageV2 Hot LRS and Queue v2, USD per 10k operations. Korea Central is equal or lower.
    storage = .024 * storage_gb + (.05*writes + .004*reads + .004*queue_ops)/10000 + .000045
    return (compute + traffic + storage + .12 * max(0, egress_gb-(100 if grants else 0))
            + 4.03 * max(0, logs_gb-(5 if grants else 0)))


def projected():
    return max(settings.forecast_usd, estimate(settings.combined_hours, grants=settings.verified_grants))


def allowed(kind):
    cap = {"demo": 40, "provider": 45, "ingest": 45, "api": 47}[kind]
    if not settings.verified_grants:
        cap = min(cap, 20)
    return (not settings.suspended and settings.combined_hours < cap and projected() < 5
            and settings.term_spend_usd < 80)


def transfer(db, size):
    """Conservative KiB units fit the existing signed SQL integer."""
    stamp = int(datetime.utcnow().strftime("%Y%m"))
    units = (size + 1023)//1024
    cap = settings.monthly_transfer_kib
    insert = pg_insert if db.bind.dialect.name == "postgresql" else sqlite_insert
    row = insert(Budget).values(key="original-transfer", window=stamp, used=units)
    if units > cap or db.execute(row.on_conflict_do_update(
            index_elements=[Budget.key],
            set_={"window": stamp, "used": case((Budget.window < stamp, units),
                                                else_=Budget.used + units)},
            where=or_(Budget.window < stamp, Budget.used <= cap-units))).rowcount != 1:
        raise HTTPException(429, "Monthly file transfer allowance reached")
