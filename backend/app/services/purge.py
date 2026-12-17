"""Keep SQL cleanup atomic. Only legacy uploads have disk copies to remove."""
import os
from pathlib import Path

from sqlalchemy import text
from ..config import settings
from ..database import SessionLocal
from ..models import Chunk, Document, DocumentFile, FileCleanup, QuizAttempt


def legacy_path(kb_id, doc_id, name):
    return Path(settings.upload_dir) / str(kb_id) / f"{doc_id}_{os.path.basename(name)}"


def original(db, doc):
    stored = db.query(DocumentFile).filter_by(kb_id=doc.kb_id, doc_id=doc.id).first()
    if stored:
        return stored.content
    if doc.generation is None:
        path = legacy_path(doc.kb_id, doc.id, doc.filename)
        if path.is_file():
            with path.open("rb") as stream:
                return stream.read(settings.max_upload_mb * 1024 * 1024 + 1)
    return None


def purge_document(db, doc):
    db.execute(text("DELETE FROM graph_checkpoints WHERE run_id IN "
                    "(SELECT id FROM chat_runs WHERE kb_id=:kb)"), {"kb": doc.kb_id})
    for model in (Chunk, DocumentFile):
        db.query(model).filter_by(kb_id=doc.kb_id, doc_id=doc.id).delete()
    db.add(FileCleanup(kb_id=doc.kb_id, doc_id=doc.id, filename=doc.filename))
    db.delete(doc)


def purge_course(db, kb):
    for doc in db.query(Document).filter_by(kb_id=kb.id).with_for_update():
        purge_document(db, doc)
    db.query(QuizAttempt).filter_by(kb_id=kb.id).delete()
    db.flush()
    db.delete(kb)


def drain_cleanup():
    with SessionLocal.begin() as db:
        for job in db.query(FileCleanup).order_by(FileCleanup.id).limit(50).with_for_update(skip_locked=True):
            try:
                legacy_path(job.kb_id, job.doc_id, job.filename).unlink(missing_ok=True)
            except OSError:
                continue
            db.delete(job)
