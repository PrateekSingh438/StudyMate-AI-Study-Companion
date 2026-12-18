"""Reserve before external I/O. Revalidate identity before attaching the object."""
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, text

from ..auth import owned_kb
from ..cost import transfer
from ..config import settings
from ..models import Budget, Document, DocumentFile, KnowledgeBase, ObjectWork, Tombstone, User
from ..ratelimit import charge_in
from . import IntegrityFailure, Postgres, Unavailable, adapter, digest, verify

MIME = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg", ".webp": "image/webp"}


def lock(db):
    if db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(8371205)"))
    else:
        db.query(Budget).filter_by(key="storage").update({"used": Budget.used})


def usage(db, owner=None):
    size = func.coalesce(Document.size_bytes, func.length(DocumentFile.content), 0)
    docs = db.query(func.sum(size)).select_from(Document).outerjoin(
        DocumentFile, DocumentFile.doc_id == Document.id)
    work = db.query(func.sum(ObjectWork.size))
    if owner:
        docs = docs.join(KnowledgeBase, KnowledgeBase.id == Document.kb_id).filter(
            KnowledgeBase.owner_id == owner.id)
        work = work.filter(ObjectWork.key.startswith(owner.storage_id + "/"))
    return int(docs.scalar() or 0) + int(work.scalar() or 0)


def reserve(db, kb_id, user, name, kind, data, request_key):
    # Capture the original session before a reservation commit expires ORM objects.
    uid, version = user.id, user.session_version
    lock(db)
    kb = owned_kb(kb_id, user, db, lock=True)
    if not user.storage_id or not kb.storage_id:
        raise HTTPException(409, "Storage identifiers unavailable")
    prefix = f"{user.storage_id}/{kb.storage_id}/"
    checksum, size = digest(data), len(data)
    token = digest((prefix + request_key).encode()) if request_key else None
    fingerprint = digest(repr((name, kind, checksum)).encode())
    pending = None
    if token:
        prior = db.query(Document).filter_by(kb_id=kb_id, upload_digest=token).first()
        if prior and (prior.filename, prior.doc_type, prior.sha256) == (name, kind, checksum):
            return prior, False
        pending = db.query(ObjectWork).filter_by(digest=token).first()
        if prior or db.get(Tombstone, token) or (pending and pending.fingerprint != fingerprint):
            raise HTTPException(409, "Upload key unavailable")
    charge_in(db, uid, "ingest", 10)
    transfer(db, size)
    if not pending and (usage(db, user) + size > settings.max_user_bytes
                        or usage(db) + size > settings.max_storage_bytes):
        raise HTTPException(413, "Storage allowance reached")
    location = pending.location if pending else settings.storage_backend
    mime = MIME[Path(name).suffix.lower()]
    key = None
    if location != "postgres":
        key = pending.key if pending else prefix + uuid4().hex + "/" + uuid4().hex
        if pending:
            pending.due = datetime.utcnow()+timedelta(days=1)
        else:
            db.add(ObjectWork(key=key, size=size, location=location, digest=token,
                              fingerprint=fingerprint, due=datetime.utcnow()+timedelta(days=1)))
        db.commit()
        etag = adapter(location).put(key, data, mime)
        lock(db)
        current = db.query(User).filter_by(id=uid, session_version=version).with_for_update().first()
        if not current or not key.startswith(current.storage_id + "/"):
            raise HTTPException(401, "Session changed")
        kb = owned_kb(kb_id, current, db, lock=True)
        pending = db.query(ObjectWork).filter_by(key=key).with_for_update().first()
        if not pending or not key.startswith(f"{current.storage_id}/{kb.storage_id}/"):
            prior = db.query(Document).filter_by(kb_id=kb_id, object_key=key).first()
            if prior:
                return prior, False
            raise HTTPException(409, "Reservation unavailable")
        db.delete(pending)
    doc = Document(kb_id=kb_id, filename=name, doc_type=kind, sha256=checksum, size_bytes=size,
                   content_type=mime, location=location, object_key=key, upload_digest=token,
                   source_version=key.split("/")[2] if key else uuid4().hex)
    db.add(doc)
    db.flush()
    doc.etag = etag if key else Postgres(db, doc).put(data)
    return doc, True


def legacy(db, doc):
    from ..services.purge import legacy_path
    raw = Postgres(db, doc).read()
    if not raw and doc.generation is None:
        path = legacy_path(doc.kb_id, doc.id, doc.filename)
        if path.is_file():
            with path.open("rb") as stream:
                raw = stream.read(settings.max_upload_mb * 1024**2 + 1)
    return raw


def original(db, doc):
    def fallback():
        raw = legacy(db, doc)
        if raw and doc.sha256:
            verify(raw, doc.size_bytes, doc.sha256)
        return raw

    if not doc.object_key:
        return fallback()
    scope = (db.query(User.storage_id, KnowledgeBase.storage_id)
             .join(KnowledgeBase, KnowledgeBase.owner_id == User.id)
             .filter(KnowledgeBase.id == doc.kb_id).first())
    if not scope or not doc.object_key.startswith(f"{scope[0]}/{scope[1]}/{doc.source_version}/"):
        raise IntegrityFailure
    if settings.read_preference == "legacy":
        raw = fallback()
        if raw:
            return raw
    try:
        raw = adapter(doc.location).get(doc.object_key, doc.etag)
        return verify(raw, doc.size_bytes, doc.sha256)
    except Unavailable:
        raw = fallback()
        if raw:
            return raw
        raise
