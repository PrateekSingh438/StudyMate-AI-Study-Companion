"""Document lifecycle within a server-authorized course."""
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from fastapi import Header, APIRouter, BackgroundTasks, Body, Depends, Form, HTTPException, Response, UploadFile
from sqlalchemy import update
from sqlalchemy.orm import Session

from ..auth import get_current_user, owned_kb
from ..config import settings
from ..jobs.dispatch import enqueue, notify_pending
from ..cost import transfer
from ..database import get_db, SessionLocal
from ..models import Document, DocumentFile, Outbox, User
from ..ratelimit import charge, charge_in
from ..schemas import DocumentOut
from ..services.decode import decode, validate
from ..services.ingest_service import DEMO, ingest_document
from ..services.purge import purge_document
from ..storage.originals import lock, original, reserve

router = APIRouter(prefix="/kb/{kb_id}/documents", tags=["documents"])


def scoped(db, user, kb_id, doc_id, lock=False):
    owned_kb(kb_id, user, db, lock=lock)
    query = db.query(Document).filter_by(kb_id=kb_id, id=doc_id)
    doc = (query.with_for_update() if lock else query).first()
    if not doc:
        raise HTTPException(404, "Document not found")
    return doc


def schedule(db, background, doc):
    enqueue(db, doc)
    snapshot = DocumentOut.model_validate(doc)
    background.add_task(ingest_document, doc.id, doc.generation)
    db.commit()
    return snapshot


@router.post("", response_model=DocumentOut)
def upload_document(kb_id: int, file: UploadFile, background: BackgroundTasks,
                    request_key: str | None = Header(None, alias="Idempotency-Key", max_length=128),
                    doc_type: str = Form("notes"), db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    owned_kb(kb_id, user, db)
    if doc_type not in ("notes", "exam"):
        raise HTTPException(400, "Use notes or exam")
    limit = settings.max_upload_mb * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, "File too large")
    # Strip surrounding spaces: citations compare a stripped filename with the stored one.
    name = Path((file.filename or "").replace("\\", "/")).name.strip()
    signatures = {".pdf": b"%PDF-", ".jpeg": b"\xff\xd8\xff", ".jpg": b"\xff\xd8\xff",
                  ".png": b"\x89PNG\r\n\x1a\n", ".webp": b"RIFF"}
    ext = Path(name).suffix.lower()
    if (len(name) > 240 or ext not in signatures or not data.startswith(signatures[ext])
            or (ext == ".webp" and data[8:12] != b"WEBP")):
        raise HTTPException(400, "Expected a PDF, JPEG, PNG or WebP file")
    if settings.storage_backend != "postgres":
        try:
            validate(data, ext)
        except ValueError:
            raise HTTPException(400, "File validation failed") from None
    doc, created = reserve(db, kb_id, user, name, doc_type, data, request_key)
    return schedule(db, background, doc) if created else doc


@router.get("", response_model=list[DocumentOut])
def list_documents(kb_id: int, background: BackgroundTasks, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    owned_kb(kb_id, user, db)
    if settings.queue_backend == "azure":
        background.add_task(notify_pending)
    return db.query(Document).filter_by(kb_id=kb_id).order_by(Document.created_at.desc()).all()


@router.delete("/{doc_id}")
def delete_document(kb_id: int, doc_id: int, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    purge_document(db, scoped(db, user, kb_id, doc_id, lock=True))
    db.commit()
    return {"deleted": doc_id}


@router.post("/{doc_id}/retry", response_model=DocumentOut)
def retry_document(kb_id: int, doc_id: int, background: BackgroundTasks,
                   db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    lock(db)
    doc = scoped(db, user, kb_id, doc_id, lock=True)
    if doc.status == "processing":
        raise HTTPException(409, "Already processing")
    charge_in(db, user.id, "ingest", 10)
    data = original(db, doc)
    if not data:
        raise HTTPException(400, "Original file unavailable. Please re-upload.")
    if not doc.object_key and doc.generation is None and not db.get(DocumentFile, doc.id):
        db.add(DocumentFile(kb_id=kb_id, doc_id=doc.id, content=data))
    result = db.execute(update(Document).where(
        Document.id == doc.id, Document.kb_id == kb_id, Document.status != "processing",
        Document.generation == doc.generation).values(
            generation=uuid4().hex, claim=None, lease_until=None, attempts=0,
            status="processing", error=None))
    if result.rowcount != 1:
        raise HTTPException(409, "Already processing")
    db.refresh(doc)
    return schedule(db, background, doc)


@router.post("/{doc_id}/page/{page}")
def document_page(kb_id: int, doc_id: int, page: int, source_version: str | None = Body(None),
                  snippet: str = Body("", embed=True, max_length=2000),
                  db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = scoped(db, user, kb_id, doc_id)
    if source_version is not None and source_version != doc.source_version:
        raise HTTPException(404, "Source changed")
    charge(user.id, "preview", 30)
    data = original(db, doc)
    if not data or data.startswith(DEMO) or page < 1:
        raise HTTPException(404, "Page unavailable")
    ext = Path(doc.filename).suffix.lower()
    version = doc.source_version
    db.close()
    try:
        png = decode(data, ext, page, snippet)
    except Exception:
        raise HTTPException(404, "Page unavailable") from None
    if scoped(db, user, kb_id, doc_id).source_version != version:
        raise HTTPException(404, "Source changed")
    with SessionLocal.begin() as meter:
        transfer(meter, len(png))
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/{doc_id}/download")
def download(kb_id: int, doc_id: int, db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    doc = scoped(db, user, kb_id, doc_id)
    charge(user.id, "preview", 30)
    data = original(db, doc)
    if not data or data.startswith(DEMO):
        raise HTTPException(404, "Original unavailable")
    version = doc.source_version
    db.close()
    if scoped(db, user, kb_id, doc_id).source_version != version:
        raise HTTPException(404, "Source changed")
    with SessionLocal.begin() as meter:
        transfer(meter, len(data))
    return Response(data, media_type="application/octet-stream",
                    headers={"Cache-Control": "no-store", "Content-Disposition": "attachment",
                             "X-Content-Type-Options": "nosniff"})


@router.post("/{doc_id}/wake", response_model=DocumentOut)
def wake(kb_id: int, doc_id: int, background: BackgroundTasks, db: Session = Depends(get_db),
         user: User = Depends(get_current_user)):
    lock(db)
    doc = scoped(db, user, kb_id, doc_id, lock=True)
    if doc.status != "processing":
        raise HTTPException(409, "No pending work")
    charge_in(db, user.id, "ingest", 10)
    job = db.query(Outbox).filter_by(doc_id=doc.id).with_for_update().first()
    now = datetime.utcnow()
    if job and not (doc.lease_until and doc.lease_until > now):
        if not job.sent or now - job.sent > timedelta(seconds=120):
            job.sent = None
    elif not job:
        enqueue(db, doc, adopting=True)
    snapshot = DocumentOut.model_validate(doc)
    background.add_task(ingest_document, doc.id, doc.generation)
    db.commit()
    return snapshot
