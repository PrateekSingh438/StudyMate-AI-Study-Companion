"""Keep SQL cleanup atomic. Only legacy uploads have disk copies to remove."""
import os
from datetime import datetime, timedelta
from ..storage import adapter, Unavailable, IntegrityFailure
from ..models import ObjectWork, Tombstone, Grant, KnowledgeBase, Budget
from pathlib import Path

from sqlalchemy import text
from ..config import settings
from ..database import SessionLocal
from ..models import Chunk, Document, DocumentFile, FileCleanup, QuizAttempt
from .provider_keys import forget


def legacy_path(kb_id, doc_id, name):
    return Path(settings.upload_dir) / str(kb_id) / f"{doc_id}_{os.path.basename(name)}"


def purge_document(db, doc):
    # Nothing writes checkpoints since the multi-hop planner was removed, but the table
    # stays until a migration drops it, so deletion still clears any old rows.
    db.execute(text("DELETE FROM graph_checkpoints WHERE run_id IN "
                    "(SELECT id FROM chat_runs WHERE kb_id=:kb)"), {"kb": doc.kb_id})
    for model in (Chunk, DocumentFile):
        db.query(model).filter_by(kb_id=doc.kb_id, doc_id=doc.id).delete()
    if doc.object_key:
        db.add(ObjectWork(key=doc.object_key, location=doc.location,
                          size=doc.size_bytes, due=datetime.utcnow()))
    for token in (doc.upload_digest, doc.source_version):
        if token and not db.get(Tombstone, token):
            db.add(Tombstone(token=token))
    if (doc.location is None or doc.generation is None
            or legacy_path(doc.kb_id, doc.id, doc.filename).is_file()):
        db.add(FileCleanup(kb_id=doc.kb_id, doc_id=doc.id, filename=doc.filename))
    db.delete(doc)


def purge_account(db, user):
    for kb in db.query(KnowledgeBase).filter_by(owner_id=user.id).order_by(KnowledgeBase.id).with_for_update():
        purge_course(db, kb)
    db.query(Grant).filter_by(user_id=user.id).delete()
    db.query(QuizAttempt).filter_by(user_id=user.id).delete()
    forget(db, user.id)
    db.query(Budget).filter(Budget.key.in_([f"{k}:{user.id}" for k in
                            ("demo", "generation", "ingest", "preview")])).delete()
    db.add(Tombstone(token=user.storage_id))
    db.flush()
    db.delete(user)


def purge_course(db, kb):
    db.add(Tombstone(token=kb.storage_id))
    prefix = f"{kb.owner.storage_id}/{kb.storage_id}/"
    # A writer can still be completing a verified PUT outside the SQL transaction.
    db.query(ObjectWork).filter(ObjectWork.key.startswith(prefix),
                                ObjectWork.due > datetime.utcnow()).update(
        {"due": datetime.utcnow() + timedelta(minutes=15)}, synchronize_session=False)
    for doc in db.query(Document).filter_by(kb_id=kb.id).with_for_update():
        purge_document(db, doc)
    db.query(QuizAttempt).filter_by(kb_id=kb.id).delete()
    db.flush()
    db.delete(kb)


def drain_cleanup():
    with SessionLocal.begin() as db:
        for work in (db.query(ObjectWork).filter(ObjectWork.due <= datetime.utcnow())
                     .order_by(ObjectWork.due).limit(50).with_for_update(skip_locked=True)):
            if db.query(Document.id).filter_by(object_key=work.key).first():
                continue
            try:
                adapter(work.location).delete(work.key)
            except (IntegrityFailure, Unavailable):
                work.due = datetime.utcnow() + timedelta(minutes=5)
                continue
            db.delete(work)
        for job in db.query(FileCleanup).order_by(FileCleanup.id).limit(50).with_for_update(skip_locked=True):
            try:
                legacy_path(job.kb_id, job.doc_id, job.filename).unlink(missing_ok=True)
            except OSError:
                continue
            db.delete(job)
