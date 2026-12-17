"""Run a real child process against the isolated pgvector schema and Azurite."""
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.config import settings
from app.database import SessionLocal
from app.jobs import dispatch, worker
from app.jobs.backfill import batch
from app.models import Chunk, Document, DocumentFile, Outbox, User
from app.services import ingest_service
from app.storage import Objects
from test_postgres import pg, job
from test_storage import azurite, PDF

pytestmark = [pytest.mark.postgres, pytest.mark.jobs]


@pytest.mark.parametrize("point", ["claimed", "committed"])
def test_real_process_exit(pg, job, azurite, monkeypatch, point):
    _, queue = azurite
    monkeypatch.setattr(settings, "queue_backend", "azure")
    with SessionLocal.begin() as db:
        item = dispatch.enqueue(db, db.get(Document, job[0]))
        message = json.dumps({"job": item.id, "generation": item.sequence})
    dispatch.notify()
    schema = pg.url.database
    assert schema == "studymate_test"
    with pg.connect() as conn:
        from sqlalchemy import text
        active = conn.scalar(text("select current_schema()"))
        assert active.startswith("test_")
    env = dict(os.environ, DATABASE_URL=os.environ["STUDYMATE_TEST_POSTGRES_URL"],
               PGOPTIONS=f"-csearch_path={active},public", PROCESS_ROLE="worker",
               QUEUE_BACKEND="azure", QUEUE_NAME=settings.queue_name, AZURITE="true")
    program = """
import os
from app.jobs import worker
from app.services import ingest_service as svc
from app.models import Chunk
svc.chunk_document = lambda *a: [1]
svc.build_chunks = lambda kb, doc, chunks: [Chunk(doc_id=doc, kb_id=kb, chunk_index=0,
                                                   index_version=2, text="child")]
def die(*args):
    os._exit(77)
if POINT == "claimed":
    svc.chunk_document = die
else:
    worker.Receipt.ack = die
worker.once()
"""
    result = subprocess.run([sys.executable, "-c", "POINT="+repr(point)+"\n"+program],
                            env=env, timeout=60, cwd=Path(__file__).parents[1])
    assert result.returncode == 77
    with SessionLocal.begin() as db:
        doc = db.get(Document, job[0])
        if point == "claimed":
            assert doc.claim and not db.query(Chunk).count()
            doc.lease_until = datetime.utcnow()-timedelta(seconds=1)
        else:
            assert doc.status == "ready" and db.query(Chunk).count() == 1
    # Advance the lease in SQL. Duplicate the still-hidden wake instead of sleeping.
    queue.send_message(message)
    worker.once()
    with SessionLocal.begin() as db:
        doc = db.get(Document, job[0])
        assert doc.status == "ready" and db.query(Chunk).count() == doc.num_chunks
        assert doc.attempts == (2 if point == "claimed" else 1)


def test_stale_generation_and_transient_claim(pg, job, azurite, monkeypatch):
    from sqlalchemy.exc import OperationalError
    _, q = azurite
    with SessionLocal.begin() as db:
        doc = db.get(Document, job[0])
        item = dispatch.enqueue(db, doc)
        q.send_message(json.dumps(dict(job=item.id, generation=item.sequence)))
        doc.generation = uuid4().hex
        dispatch.enqueue(db, doc)
    worker.once()
    with SessionLocal() as db:
        assert db.query(Document).one().attempts == 0
    dispatch.notify()
    with monkeypatch.context() as fault:
        fault.setattr(ingest_service, "lock", Mock(side_effect=OperationalError(None, None, Exception())))
        with pytest.raises(OperationalError):
            worker.once()
    with SessionLocal() as db:
        doc = db.query(Document).one()
        assert not doc.claim and not doc.attempts
        item = db.query(Outbox).one()
        q.send_message(json.dumps(dict(job=item.id, generation=item.sequence)))
    worker.once()
    with SessionLocal() as db:
        assert db.query(Document).one().status == "ready"


def test_migration_race_and_blob_rollback(pg, job, azurite, monkeypatch):
    with SessionLocal.begin() as db:
        db.query(DocumentFile).one().content = PDF
    put = Objects.put

    def change_generation(*args):
        tag = put(*args)
        with SessionLocal.begin() as db:
            db.query(Document).one().generation = uuid4().hex
        return tag

    with monkeypatch.context() as fault:
        fault.setattr(Objects, "put", change_generation)
        assert batch("azure")["failures"] == 1
    with SessionLocal() as db:
        assert db.query(Document).one().object_key is None
    assert batch("azure")["verified"] == 1
    monkeypatch.setattr(settings, "read_preference", "verified")
    with SessionLocal() as db:
        assert ingest_service.original(db, db.query(Document).one()) == PDF
    monkeypatch.setattr(settings, "read_preference", "legacy")
    with SessionLocal() as db:
        assert ingest_service.original(db, db.query(Document).one()) == PDF
        assert db.query(DocumentFile).one().content == PDF


def test_owner_change_blocks_worker(pg, job):
    with SessionLocal.begin() as db:
        doc = db.get(Document, job[0])
        dispatch.enqueue(db, doc)
        doc.kb.owner = User(email="different@example.org", hashed_password="unused")
    ingest_service.ingest_document(*job)
    with SessionLocal() as db:
        assert db.query(Document).one().attempts == 0 and not db.query(Chunk).count()
