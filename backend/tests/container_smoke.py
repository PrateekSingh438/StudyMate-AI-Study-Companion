"""Container smoke check. Run only inside a disposable Linux test container, never against shared data."""
import os
from pathlib import Path
import sys
from time import monotonic

assert os.environ["DATABASE_URL"].endswith("@127.0.0.1:5432/sm_stage_local")
assert os.environ["AZURITE"] == "true"
from app.database import SessionLocal, init_db
from app.jobs.dispatch import enqueue
from app.models import Chunk, Document, User, KnowledgeBase
from app.services.decode import decode
from app.services.purge import purge_account
from app.storage.azure import container, queue
from app.storage.originals import original, reserve


def smoke():
    action = sys.argv[1]
    if action == "init":
        init_db()
        container().create_container()
        queue().create_queue()
        with SessionLocal.begin() as db:
            db.add(KnowledgeBase(owner=User(email="smoke@example.org", hashed_password="unused"),
                                 name="Synthetic"))
        return
    with SessionLocal() as db:
        if action == "submit":
            kb = db.query(KnowledgeBase).one()
            content = (Path(__file__).parent/"fixtures/DS_notes.pdf").read_bytes()
            doc, created = reserve(db, kb.id, kb.owner, "smoke.pdf", "notes", content, "smoke")
            assert created
            enqueue(db, doc)
            db.commit()
            # Deliberately exit before sending the notification.
            return
        if action == "check":
            doc = db.query(Document).one()
            assert doc.status == "ready" and db.query(Chunk).count() == doc.num_chunks > 0
            assert decode(original(db, doc), ".pdf", 1).startswith(b"\x89PNG")
            assert not list(queue().peek_messages())
            purge_account(db, db.query(User).one())
            db.commit()
            return
        assert action == "deleted"
        assert not db.query(Document).count() and not list(container().list_blobs())
        assert not db.query(User).count()


if __name__ == "__main__":
    start = monotonic()
    smoke()
    print(sys.argv[1], monotonic()-start)
