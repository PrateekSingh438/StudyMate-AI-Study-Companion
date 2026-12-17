"""The document is its own durable job. Only the current lease may publish."""
import logging
from datetime import datetime, timedelta
from pathlib import Path
from threading import BoundedSemaphore
from uuid import uuid4

from sqlalchemy import exists, or_, update

from ..config import settings
from ..database import SessionLocal
from ..models import Chunk, Document
from ..rag.chunker import chunk_document
from ..rag.store import build_chunks
from .decode import decode
from .purge import drain_cleanup, original

logger = logging.getLogger(__name__)
_slots = BoundedSemaphore(2)
DEMO = b"STUDYMATE-DEMO:"


def available(now):
    return or_(Document.lease_until.is_(None), Document.lease_until <= now)


def ingest_document(doc_id, generation):
    with _slots:
        _run(doc_id, generation)


def _run(doc_id, generation):
    now, claim = datetime.utcnow(), uuid4().hex
    job = update(Document).where(Document.id == doc_id, Document.status == "processing",
                                 Document.generation == generation)
    with SessionLocal.begin() as db:
        result = db.execute(job.where(available(now)).values(
            claim=claim, lease_until=now + timedelta(minutes=15), attempts=Document.attempts + 1))
        if result.rowcount != 1:
            return
        doc = db.get(Document, doc_id)
        kb_id, name, kind, attempts = doc.kb_id, doc.filename, doc.doc_type, doc.attempts
        data = original(db, doc)

    owned = job.where(Document.claim == claim)
    reason = "Processing failed. Check the file and try again."
    try:
        if attempts > 3 or not data or len(data) > settings.max_upload_mb * 1024 * 1024:
            raise ValueError()
        if data.startswith(DEMO):
            pages, skipped = [{"page": 1, "text": data[len(DEMO):].decode()}], 0
        else:
            pages, skipped = decode(data, Path(name).suffix.lower())
        chunks = chunk_document(pages, name, kind)
        if not chunks:
            reason = "No readable text found. Try a clearer scan."
            raise ValueError()
        rows = build_chunks(kb_id, doc_id, chunks)
        with SessionLocal.begin() as db:
            result = db.execute(owned.where(Document.lease_until > datetime.utcnow()).values(
                status="ready", active_index=2, claim=None, lease_until=None, error=None,
                num_chunks=len(rows), skipped_pages=skipped))
            if result.rowcount == 1:
                db.query(Chunk).filter_by(doc_id=doc_id, kb_id=kb_id, index_version=2).delete()
                db.add_all(rows)
    except Exception:
        logger.warning("Document indexing failed for job %s", claim)
        # The publishing transaction already rolled back. Retain previous vectors.
        with SessionLocal.begin() as db:
            db.execute(owned.values(status="failed", claim=None, lease_until=None, error=reason))


def recover():
    drain_cleanup()
    with SessionLocal.begin() as db:
        # Check only legacy rows. Current publishers cannot commit ready without chunks.
        db.execute(update(Document).where(
            Document.generation.is_(None), Document.status == "ready",
            ~exists().where(Chunk.index_version == Document.active_index,
                            Chunk.doc_id == Document.id, Chunk.kb_id == Document.kb_id)
        ).values(status="failed", num_chunks=0, error="Missing search data. Retry to rebuild."))
        jobs = (db.query(Document.id, Document.generation).filter(
            Document.status == "processing", available(datetime.utcnow()))
            .order_by(Document.id).limit(10).all())
    for job in jobs:
        ingest_document(*job)
