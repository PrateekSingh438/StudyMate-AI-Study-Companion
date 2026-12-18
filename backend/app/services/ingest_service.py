"""One global admission slot. Document claim, generation and owner fence every write."""
from datetime import datetime, timedelta
import logging
import math
from pathlib import Path
from subprocess import TimeoutExpired
from threading import Event, Thread
from time import monotonic
from uuid import uuid4

from sqlalchemy import func
from sqlalchemy.exc import OperationalError, TimeoutError as PoolTimeout

from ..config import settings
from ..runtime import report
from ..cost import allowed
from ..database import SessionLocal
from ..jobs.dispatch import enqueue, notify_pending, quarantine, repair
from ..models import Chunk, Document, Outbox, KnowledgeBase, User
from ..rag.chunker import chunk_document
from ..rag.store import build_chunks
from ..storage import Unavailable
from ..storage.originals import lock, original
from .decode import decode
from .purge import drain_cleanup

DEMO = b"STUDYMATE-DEMO:"
draining = Event()
LEASE = timedelta(seconds=120)


def now(db):
    if db.bind.dialect.name == "postgresql":
        return db.query(func.timezone("UTC", func.clock_timestamp())).scalar()
    return datetime.utcnow()


def ingest_document(doc_id, generation):
    if settings.queue_backend == "azure":
        notify_pending()
    else:
        execute(doc_id, generation)


def current(db, doc_id, generation, job_id, claim=None):
    if db.bind.dialect.name == "sqlite":
        lock(db)
    item = (db.query(Document, User.storage_id).join(KnowledgeBase, Document.kb_id == KnowledgeBase.id)
            .join(User, User.id == KnowledgeBase.owner_id).filter(
                Document.id == doc_id, Document.generation == generation,
                Document.status == "processing").with_for_update().first())
    if not item:
        return
    doc, owner_storage_id = item
    job = db.query(Outbox).filter_by(doc_id=doc_id).with_for_update().first()
    if job is None and job_id is None:
        job = enqueue(db, doc, adopting=True, owner_storage_id=owner_storage_id)
    if (not job or job.generation != generation or job.owner != owner_storage_id
            or job.source != doc.source_version or (job_id and job.id != job_id)):
        return
    if claim and (doc.claim != claim or not doc.lease_until or doc.lease_until <= now(db)):
        return
    return doc, job


def execute(doc_id, generation, job_id=None, *, receipt=None):
    """Return zero to ACK, a delay to release, or None on uncertain ownership."""
    started = monotonic()
    token = uuid4().hex
    with SessionLocal.begin() as db:
        lock(db)
        pair = current(db, doc_id, generation, job_id)
        if not pair:
            return 0
        doc, job = pair
        stamp = now(db)
        if job.available > stamp:
            return min(120, math.ceil((job.available-stamp).total_seconds()))
        if not allowed("ingest"):
            return 120
        if draining.is_set() or db.query(Document.id).filter(
                Document.status == "processing", Document.lease_until > stamp).first():
            return 30
        if doc.attempts >= 3:
            quarantine(doc, job, "exhausted")
            return 0
        doc.claim, doc.lease_until = token, stamp + LEASE
        doc.attempts += 1
        attempt = doc.attempts
        age = max(0, (stamp-job.available).total_seconds())
        fence = (doc_id, generation, job.id, token)
        kb_id, name, kind = doc.kb_id, doc.filename, doc.doc_type
    finished, lost = Event(), Event()
    success = False

    def valid():
        return not (draining.is_set() or lost.is_set()) and monotonic() - started < 900

    def renew():
        try:
            if receipt:
                receipt.renew()
            with SessionLocal.begin() as db:
                pair = current(db, *fence)
                if not pair or not valid():
                    lost.set()
                    return
                pair[0].lease_until = now(db) + LEASE
        except Exception:
            lost.set()

    def heartbeat():
        while not finished.wait(30) and valid():
            renew()

    thread = Thread(target=heartbeat, daemon=True)
    thread.start()
    try:
        reason = "invalid"
        try:
            with SessionLocal() as db:
                pair = current(db, *fence)
                if not pair:
                    return None
                data = original(db, pair[0])
            if not data or len(data) > settings.max_upload_mb * 1024**2:
                raise ValueError
            if data.startswith(DEMO):
                pages, skipped = [{"page": 1, "text": data[len(DEMO):].decode()}], 0
            else:
                pages, skipped = decode(data, Path(name).suffix.lower())
            if not valid():
                return None
            chunks = chunk_document(pages, name, kind)
            if not chunks:
                reason = "empty"
                raise ValueError
            rows = build_chunks(kb_id, doc_id, chunks)
            finished.set()
            thread.join()
            if receipt and valid():
                renew()
            if not valid():
                return None
            with SessionLocal.begin() as db:
                pair = current(db, *fence)
                if not pair or pair[0].kb_id != kb_id:
                    return None
                doc, job = pair
                db.query(Chunk).filter_by(doc_id=doc_id, kb_id=kb_id, index_version=2).delete()
                db.add_all(rows)
                db.flush()
                if not valid() or doc.lease_until <= now(db):
                    db.rollback()
                    return None
                doc.status, doc.active_index, doc.num_chunks = "ready", 2, len(rows)
                doc.skipped_pages = skipped
                doc.claim = doc.lease_until = doc.error = None
            success = True
            return 0
        except (Unavailable, OperationalError, PoolTimeout, TimeoutError, TimeoutExpired):
            reason = "transient"
        except Exception:
            logging.warning("Document indexing failed")
        finished.set()
        thread.join()
        if not valid():
            return None
        if receipt:
            renew()
            if not valid():
                return None
        with SessionLocal.begin() as db:
            pair = current(db, *fence)
            if not pair:
                return None
            doc, job = pair
            if reason == "transient" and doc.attempts < 3:
                delay = (30, 120)[doc.attempts-1]
                doc.claim = doc.lease_until = None
                job.available = now(db) + timedelta(seconds=delay)
                job.sent = now(db) if receipt else None
                return delay
            quarantine(doc, job, "exhausted" if reason == "transient" else reason)
            return 0
    finally:
        report("ingest", started, attempt=attempt, queue_seconds=age, success=success, lost=lost.is_set())
        finished.set()
        thread.join()


def recover():
    drain_cleanup()
    for job in repair():
        ingest_document(*job)
