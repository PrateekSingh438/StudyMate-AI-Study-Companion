"""A single restartable inventory/copy batch. No embedding or deletion."""
import argparse
from datetime import datetime, timedelta
import json
from pathlib import Path
from uuid import uuid4

from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError

from ..config import settings
from ..cost import transfer, allowed
from ..services.decode import validate
from fastapi import HTTPException
from ..database import SessionLocal
from ..models import Document, DocumentFile, ObjectWork, Tombstone
from ..storage import IntegrityFailure, Unavailable, adapter, digest, verify
from ..storage.originals import MIME, legacy, lock, original, usage


def _identity(doc):
    return (doc.kb.owner.storage_id, doc.kb.storage_id, doc.source_version, doc.generation)


def _copy(doc_id, identity, raw, mime, location):
    owner, course, source, generation = identity
    token = digest(repr(("migration", identity, location, digest(raw))).encode())
    with SessionLocal.begin() as db:
        lock(db)
        transfer(db, len(raw))
        work = db.query(ObjectWork).filter_by(digest=token).first()
        if work:
            work.due = datetime.utcnow()+timedelta(days=1)
        else:
            if usage(db) + len(raw) > settings.max_storage_bytes:
                raise Unavailable
            key = f"{owner}/{course}/{source}/{uuid4().hex}"
            work = ObjectWork(key=key, digest=token, location=location, size=len(raw),
                              due=datetime.utcnow()+timedelta(days=1))
            db.add(work)
        key = work.key
    etag = adapter(location).put(key, raw, mime)
    with SessionLocal.begin() as db:
        lock(db)
        doc = db.query(Document).filter_by(id=doc_id, generation=generation).with_for_update().first()
        work = db.query(ObjectWork).filter_by(key=key).with_for_update().first()
        if not doc or doc.object_key or not work or db.get(Tombstone, source):
            raise IntegrityFailure
        db.refresh(doc.kb, with_for_update=True)
        if _identity(doc) != identity:
            raise IntegrityFailure
        verify(legacy(db, doc), len(raw), digest(raw))
        doc.size_bytes, doc.sha256, doc.etag = len(raw), digest(raw), etag
        doc.object_key, doc.location, doc.content_type = key, location, mime
        db.delete(work)


def batch(location, after=0, dry_run=False):
    if not dry_run and not allowed("ingest"):
        raise RuntimeError("Migration paused")
    summary = dict(cursor=after, dry_run=dry_run, scanned=0, bytes=0, eligible=0, copied=0,
                   verified=0, verified_bytes=0, failures=0, exceptions=[])
    with SessionLocal() as db:
        records = (db.query(Document.id, Document.source_version, func.length(DocumentFile.content))
                   .outerjoin(DocumentFile, Document.id == DocumentFile.doc_id)
                   .filter(Document.id > after).order_by(Document.id).limit(11).all())
    for doc_id, source, length in records[:10]:
        reason = None
        size = length or 0
        try:
            with SessionLocal() as db:
                doc = db.get(Document, doc_id)
                if not doc or not doc.kb or not doc.kb.owner or not source or doc.source_version != source:
                    raise IntegrityFailure
                identity = _identity(doc)
                if not all(identity[:3]):
                    raise IntegrityFailure
                suffix = Path(doc.filename).suffix.lower()
                mime = MIME.get(suffix)
                size = doc.size_bytes or size
                if summary['bytes'] + size > 50 * 1024**2 and summary['scanned']:
                    break
                if size > settings.max_upload_mb * 1024**2:
                    reason = "oversize"
                elif doc.object_key:
                    if not doc.object_key.startswith("/".join(identity[:3])+"/"):
                        raise IntegrityFailure
                    if summary["bytes"] + size > 50 * 1024**2:
                        break
                    if not dry_run:
                        verify(adapter(doc.location).get(doc.object_key, doc.etag), size, doc.sha256)
                    raw = None
                else:
                    raw = original(db, doc)
                    size = len(raw or b"")
                    if not raw:
                        reason = "missing"
                    elif raw.startswith(b"STUDYMATE-DEMO:"):
                        reason = "snippet-only"
                    elif not mime or size > settings.max_upload_mb * 1024**2:
                        reason = "unsupported"
                    elif summary["bytes"] + size > 50 * 1024**2:
                        break
            if not reason:
                summary["eligible"] += 1
                if not dry_run:
                    if raw:
                        validate(raw, suffix)
                        _copy(doc_id, identity, raw, mime, location)
                        summary["copied"] += 1
                    summary["verified"] += 1
                    summary["verified_bytes"] += size
        except (Unavailable, IntegrityFailure, SQLAlchemyError, OSError, HTTPException, ValueError):
            summary["failures"] += 1
            reason = "verification-failed"
        if reason:
            summary["exceptions"].append(dict(source=source, reason=reason, size=size))
        summary["scanned"] += 1
        summary["bytes"] += size
        summary["cursor"] = doc_id
    summary["more"] = len(records) > summary["scanned"]
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", required=True, choices=("azure", "local"))
    parser.add_argument("--after", type=int, default=0)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--manifest", required=True, type=Path)
    args = parser.parse_args()
    with args.manifest.open("x", encoding="utf8") as file:
        result = batch(args.destination, args.after, not args.apply)
        json.dump(result, file, indent=2)
    raise SystemExit(int(bool(result["failures"])))
