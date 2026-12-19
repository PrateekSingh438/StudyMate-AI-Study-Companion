"""The queue only wakes a worker. SQL owns job state and retries."""
from datetime import datetime, timedelta
import json
import logging
from time import monotonic
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import exists, or_, update
from sqlalchemy.exc import OperationalError, TimeoutError as PoolTimeout

from ..runtime import report
from ..config import settings
from ..database import SessionLocal
from ..models import Chunk, Document, KnowledgeBase, Outbox, User
from ..storage.originals import lock


def enqueue(db, doc, *, adopting=False, owner_storage_id=None):
    db.flush()
    lock(db)
    if not adopting and db.query(Document).filter_by(status="processing").count() > settings.max_jobs:
        raise HTTPException(429, "Indexing queue full")
    item = db.query(Outbox).filter_by(doc_id=doc.id).first()
    if not item:
        item = Outbox(id=uuid4().hex, doc_id=doc.id, sequence=0)
        db.add(item)
    item.sequence += 1
    item.source = doc.source_version
    item.owner = doc.kb.owner.storage_id if owner_storage_id is None else owner_storage_id
    item.generation, item.available = doc.generation, datetime.utcnow()
    item.quarantine = item.sent = None
    db.flush()
    return item


def notify_pending():
    try:
        notify()
    except (OperationalError, PoolTimeout):
        logging.warning("Dispatch deferred")


def notify(limit=10, *, stranded=False):
    from ..cost import allowed
    if not allowed("ingest"):
        return
    from ..storage.azure import queue
    now = datetime.utcnow()
    with SessionLocal() as db:
        due = Outbox.sent.is_(None)
        if stranded:
            due = or_(due, Outbox.sent < now - timedelta(minutes=16))
        pending = (db.query(Outbox.id, Outbox.sequence, Outbox.available)
                   .join(Document).filter(due, Document.status == "processing",
                                          or_(Document.lease_until.is_(None), Document.lease_until <= now))
                   .order_by(Outbox.available).limit(limit).all())
    start = monotonic()
    for key, seq, when in pending:
        try:
            with SessionLocal.begin() as db:
                row = (db.query(Outbox).filter_by(id=key, sequence=seq, available=when)
                       .filter(due).with_for_update(skip_locked=True).first())
                if not row:
                    continue
                queue().send_message(json.dumps({"job": key, "generation": seq}),
                                     visibility_timeout=max(0, int((when-now).total_seconds())))
                row.sent = now
        except Exception:
            report("dispatch_failed", start, pending=len(pending))
            logging.warning("Outbox send deferred")
            break


def repair():
    now = datetime.utcnow()
    with SessionLocal.begin() as db:
        lock(db)
        db.execute(update(Document).where(
            Document.generation.is_(None), Document.status == "ready",
            ~exists().where(Chunk.index_version == Document.active_index,
                            Chunk.doc_id == Document.id, Chunk.kb_id == Document.kb_id)
        ).values(status="failed", num_chunks=0, error="Missing search data. Retry to rebuild."))
        # A notification may outlive its authority. Never rebind that job to a
        # different principal or keep waking a worker that must reject it.
        changed = or_(Outbox.owner.is_distinct_from(User.storage_id),
                      Outbox.source.is_distinct_from(Document.source_version),
                      Outbox.generation.is_distinct_from(Document.generation))
        candidates = (db.query(Document, Outbox, User.storage_id)
                      .outerjoin(Outbox, Outbox.doc_id == Document.id)
                      .join(KnowledgeBase, KnowledgeBase.id == Document.kb_id)
                      .outerjoin(User, User.id == KnowledgeBase.owner_id)
                      .filter(Document.status == "processing",
                              or_(Outbox.id.is_(None), Document.lease_until <= now, changed))
                      .with_for_update(of=Document, skip_locked=True).limit(100))
        for doc, item, owner in candidates:
            if item and (item.owner, item.source, item.generation) != (
                    owner, doc.source_version, doc.generation):
                quarantine(doc, item, "scope-changed")
                continue
            if not owner or not doc.source_version:
                doc.status, doc.error = "failed", "Source unavailable"
                doc.lease_until = doc.claim = None
                continue
            item = item or enqueue(db, doc, adopting=True, owner_storage_id=owner)
            if doc.lease_until and doc.lease_until <= now:
                item.sent = None
                doc.claim = doc.lease_until = None
                if doc.attempts >= 3:
                    quarantine(doc, item, "exhausted")
        db.flush()
        jobs = (db.query(Document.id, Document.generation).join(Outbox).filter(
            Document.status == "processing", Document.lease_until.is_(None), Outbox.available <= now)
            .order_by(Outbox.available).limit(10).all())
    if settings.queue_backend == "azure":
        notify(100, stranded=True)
        return []
    return jobs


def quarantine(doc, item, code):
    doc.status, item.quarantine = "failed", code
    doc.claim = doc.lease_until = None
    doc.error = ("No readable text found. Try a clearer scan." if code == "empty"
                 else "Processing failed. Check the file and try again.")
