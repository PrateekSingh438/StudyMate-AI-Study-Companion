"""Knowledge base CRUD. Every route depends on get_current_user and filters by
owner_id, so a user can only ever see or touch their own knowledge bases."""
from fastapi import APIRouter, Depends, BackgroundTasks, HTTPException
from sqlalchemy.orm import Session
from ..database import get_db
from ..jobs.dispatch import enqueue
from ..storage.originals import lock, usage
from ..config import settings
from ..models import User, KnowledgeBase, Document, DocumentFile
from ..schemas import KBCreate, KBOut
from ..auth import get_current_user, owned_kb
from ..services.purge import purge_course
from ..services.ingest_service import ingest_document
from ..ratelimit import charge
from ..demo_content import DEMO_NOTES, DEMO_EXAM

router = APIRouter(prefix="/kb", tags=["knowledge_bases"])


@router.post("", response_model=KBOut)
def create_kb(body: KBCreate, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    kb = KnowledgeBase(name=body.name, owner_id=user.id)
    db.add(kb)
    db.commit()
    db.refresh(kb)
    return kb


def _seed_doc(db: Session, kb_id: int, filename: str, doc_type: str, text: str):
    doc = Document(filename=filename, doc_type=doc_type, status="processing", kb_id=kb_id)
    db.add(doc)
    db.flush()
    # The demo is a trusted, server-provided text source.
    db.add(DocumentFile(doc_id=doc.id, kb_id=kb_id, content=b"STUDYMATE-DEMO:" + text.encode()))
    enqueue(db, doc)
    return doc.id, doc.generation


@router.post("/demo", response_model=KBOut)
def create_demo_kb(background: BackgroundTasks, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    charge(user.id, "demo", 3)
    lock(db)
    size = len(DEMO_NOTES.encode()) + len(DEMO_EXAM.encode()) + 2 * len(b"STUDYMATE-DEMO:")
    if usage(db, user) + size > settings.max_user_bytes or usage(db) + size > settings.max_storage_bytes:
        raise HTTPException(413, "Storage allowance reached")
    kb = KnowledgeBase(name="Data Structures (Demo)", owner_id=user.id)
    db.add(kb)
    db.flush()
    jobs = [_seed_doc(db, kb.id, "DS_notes.pdf", "notes", DEMO_NOTES),
            _seed_doc(db, kb.id, "DS_exam.pdf", "exam", DEMO_EXAM)]
    db.commit()
    for job in jobs:
        background.add_task(ingest_document, *job)
    return kb


@router.get("", response_model=list[KBOut])
def list_kbs(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return (db.query(KnowledgeBase)
            .filter_by(owner_id=user.id)
            .order_by(KnowledgeBase.created_at.desc())
            .all())


@router.get("/{kb_id}", response_model=KBOut)
def get_kb(kb_id: int, db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    return owned_kb(kb_id, user, db)


@router.delete("/{kb_id}")
def delete_kb(kb_id: int, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    kb = owned_kb(kb_id, user, db, lock=True)
    purge_course(db, kb)
    db.commit()
    return {"deleted": kb_id}
