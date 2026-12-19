import json
from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest

from app.config import settings
from app.database import SessionLocal
from app.models import Chunk, Document
from app.services import ingest_service as ingest
from test_storage import azurite, local, send

pytestmark = pytest.mark.jobs


def test_repair_and_ingest_without_user_profile_reads(local, owner, client, monkeypatch):
    from sqlalchemy import event
    from app.jobs.dispatch import repair
    from app.models import Outbox
    from app.storage.originals import original

    monkeypatch.setattr("app.routers.documents.ingest_document", Mock())
    assert send(client, local, owner).is_success
    with SessionLocal.begin() as db:
        db.query(Outbox).delete()
        engine = db.get_bind()

    def check_columns(conn, cursor, statement, *args):
        assert "hashed_password" not in statement and "users.email" not in statement

    event.listen(engine, "before_cursor_execute", check_columns)
    try:
        repair()
        with SessionLocal() as db:
            job = db.query(Outbox).one()
            doc, _ = ingest.current(db, job.doc_id, job.generation, job.id)
            assert original(db, doc)
    finally:
        event.remove(engine, "before_cursor_execute", check_columns)


def test_dispatch_loss_receipt_and_duplicate(local, owner, client, monkeypatch, azurite):
    from app.jobs import dispatch, worker
    from app.models import Outbox
    _, queue = azurite
    monkeypatch.setattr(settings, "queue_backend", "azure")
    monkeypatch.setattr(settings, "storage_backend", "azure")
    with monkeypatch.context() as fault:
        fault.setattr(queue, "send_message", Mock(side_effect=TimeoutError))
        assert send(client, local, owner).is_success
    with SessionLocal() as db:
        assert db.query(Outbox).one().sent is None
    dispatch.repair()
    msg = next(iter(queue.receive_messages(visibility_timeout=120)))
    assert set(json.loads(msg.content)) == {"job", "generation"}
    receipt = worker.Receipt(queue, msg)
    old = receipt.token
    receipt.renew()
    assert receipt.token != old
    queue.send_message(msg.content)
    with monkeypatch.context() as fault:
        fault.setattr(queue, "delete_message", Mock(side_effect=TimeoutError))
        with pytest.raises(TimeoutError):
            worker.handle(receipt)
    worker.once()
    with SessionLocal() as db:
        doc = db.query(Document).one()
        assert doc.attempts == 1 and doc.status == "ready" and db.query(Chunk).count()
    receipt.ack()
    queue.send_message("invalid")
    worker.once()
    assert not list(queue.peek_messages())


def test_backoff_and_quarantine(local, owner, client, monkeypatch):
    from app.models import Outbox
    from app.storage import Unavailable
    monkeypatch.setattr(ingest, "original", Mock(side_effect=Unavailable))
    send(client, local, owner)
    for attempt, seconds in enumerate((30, 120), 1):
        with SessionLocal.begin() as db:
            job = db.query(Outbox).one()
            assert db.query(Document).one().attempts == attempt
            assert seconds-5 <= (job.available - datetime.utcnow()).total_seconds() <= seconds
            job.available = datetime.utcnow()
        ingest.recover()
    with SessionLocal() as db:
        doc = db.query(Document).one()
        assert doc.status == "failed" and doc.attempts == 3
        assert db.query(Outbox).one().quarantine == "exhausted"


def test_stolen_receipt_fences_publication(local, owner, client, monkeypatch):
    from app.jobs import worker
    from app.models import Outbox
    monkeypatch.setattr(ingest, "ingest_document", Mock())
    monkeypatch.setattr("app.routers.documents.ingest_document", Mock())
    send(client, local, owner)
    with SessionLocal() as db:
        job = db.query(Outbox).one()
        payload = json.dumps(dict(job=job.id, generation=job.sequence))
    receipt = Mock(content=payload)
    receipt.renew.side_effect = TimeoutError
    worker.handle(receipt)
    receipt.ack.assert_not_called()
    with SessionLocal.begin() as db:
        assert not db.query(Chunk).count()
        doc = db.query(Document).one()
        assert doc.status == "processing"
        doc.lease_until = datetime.utcnow() - timedelta(seconds=5)


def test_repair_quarantines_changed_authority(local, owner, client, monkeypatch):
    from app.jobs.dispatch import repair
    from app.models import KnowledgeBase, Outbox, User
    monkeypatch.setattr("app.routers.documents.ingest_document", Mock())
    send(client, local, owner)
    with SessionLocal.begin() as db:
        db.query(KnowledgeBase).one().owner = User(email="reassigned@example.org", hashed_password="unused")
    assert not repair()
    with SessionLocal() as db:
        assert db.query(Outbox).one().quarantine == "scope-changed"
        assert db.query(Document).one().status == "failed"
        assert not db.query(Chunk).count()


@pytest.mark.fast
def test_worker_drains_queue_within_limits(monkeypatch):
    from app.jobs import worker
    from app.services.ingest_service import draining

    calls = iter([True, True, False, True])
    monkeypatch.setattr(worker, "once", lambda: next(calls))
    assert worker.drain() == 2  # stops at the first empty receive

    monkeypatch.setattr(worker, "once", lambda: True)
    assert worker.drain(limit=3) == 3
    ticks = iter([0, 0, 100, 400, 400])
    assert worker.drain(deadline=300, clock=lambda: next(ticks)) == 2

    draining.set()
    try:
        assert worker.drain() == 0
    finally:
        draining.clear()
