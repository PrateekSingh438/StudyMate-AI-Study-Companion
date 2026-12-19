"""Recover missed notifications and deletions without importing model runners."""
import logging
from time import monotonic
from ..runtime import report
from ..database import SessionLocal
from ..storage.originals import usage
from ..models import Document, ObjectWork

from .dispatch import repair
from ..services.purge import drain_cleanup


def run():
    start = monotonic()
    drain_cleanup()
    repair()
    from ..services.chat_runs import expire_abandoned
    expire_abandoned()
    with SessionLocal() as db:
        report("reconcile", start, storage_bytes=usage(db), pending=db.query(ObjectWork).count(),
               failed=db.query(Document).filter_by(status="failed").count())


if __name__ == "__main__":
    try:
        run()
    except Exception:
        logging.error("Reconciliation deferred")
        raise SystemExit(1) from None
