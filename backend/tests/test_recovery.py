from datetime import datetime, timedelta
from unittest.mock import Mock

from cryptography.fernet import Fernet
import pytest

from app.config import settings
from app.database import SessionLocal
from app.models import Document, DocumentFile, Chunk, ObjectWork, Tombstone, User
from app.services.purge import drain_cleanup
from app.storage import IntegrityFailure, Unavailable
from test_storage import local, send, PDF

pytestmark = pytest.mark.storage


def test_resumable_migration(client, owner, local, monkeypatch):
    from app.jobs.backfill import batch
    from app.storage.originals import original
    monkeypatch.setattr(settings, "storage_backend", "postgres")
    send(client, local, owner)
    with SessionLocal.begin() as db:
        db.add(Document(kb_id=1, filename="absent.pdf", status="failed"))
        count = db.query(Chunk).count()
    assert batch("local", dry_run=True)["eligible"] == 1
    with monkeypatch.context() as fault:
        fault.setattr("app.storage.Objects.put", Mock(side_effect=Unavailable))
        assert batch("local")["failures"] == 1
    assert batch("local")["verified_bytes"] == len(PDF)
    result = batch("local")
    assert result["exceptions"][0]["reason"] == "missing"
    assert result["copied"] == 0
    with SessionLocal() as db:
        doc = db.get(Document, 1)
        assert db.query(Chunk).count() == count and doc.object_key
        assert db.query(DocumentFile).one().content == PDF
        monkeypatch.setattr(settings, "read_preference", "verified")
        with monkeypatch.context() as fault:
            fault.setattr("app.storage.Objects.get", Mock(side_effect=Unavailable))
            assert original(db, doc) == PDF
            fault.setattr("app.storage.Objects.get", Mock(side_effect=IntegrityFailure))
            with pytest.raises(IntegrityFailure):
                original(db, doc)
    assert client.post(local+"/1/page/1", headers=owner, json={}).is_success
    assert client.post(local+"/1/retry", headers=owner).is_success


@pytest.mark.parametrize("target", ["document", "course", "account"])
def test_restore_replays_tombstones(client, owner, local, target, tmp_path):
    from app.jobs.restore import replay
    from app import database
    send(client, local, owner)
    with SessionLocal() as db:
        assert db.query(Document).one().object_key
    database.engine.dispose()
    path = tmp_path / "test.db"
    cipher = Fernet(Fernet.generate_key())
    backup = cipher.encrypt(path.read_bytes())
    url = dict(document=local+"/1", course="/kb/1", account="/auth/me")[target]
    assert client.delete(url, headers=owner).is_success
    with SessionLocal() as db:
        tokens = [t.token for t in db.query(Tombstone)]
    assert tokens
    database.engine.dispose()
    path.write_bytes(cipher.decrypt(backup))
    with SessionLocal.begin() as db:
        replay(db, tokens)
    with SessionLocal.begin() as db:
        replay(db, tokens)
        assert not db.query(Document).count() and not db.query(Chunk).count()
        assert db.query(User).count() == int(target != "account")
    drain_cleanup()
    assert client.get(local+"/1/download", headers=owner).status_code in (401, 404)


def test_abandoned_upload_cleanup(local, owner, client, monkeypatch):
    with monkeypatch.context() as fault:
        fault.setattr("app.storage.Objects.get", Mock(side_effect=Unavailable))
        assert send(client, local, owner).status_code == 503
    drain_cleanup()
    with SessionLocal.begin() as db:
        assert not db.query(Document).count()
        db.query(ObjectWork).one().due = datetime.utcnow()-timedelta(seconds=1)
    drain_cleanup()
    with SessionLocal() as db:
        assert not db.query(ObjectWork).count()
    assert send(client, local, owner).is_success
    drain_cleanup()
    assert client.get(local+"/1/download", headers=owner).content == PDF


def test_inventory_cursor_and_explicit_demo_exceptions(local):
    from app.jobs.backfill import batch
    with SessionLocal.begin() as db:
        for i in range(12):
            doc = Document(filename="notes.pdf", kb_id=1)
            db.add(doc)
            db.flush()
            content = b"STUDYMATE-DEMO:sample" if i % 3 == 0 else PDF
            db.add(DocumentFile(doc_id=doc.id, kb_id=1, content=content))
    first = batch("local", dry_run=True)
    last = batch("local", after=first["cursor"], dry_run=True)
    assert first["scanned"] == 10 and first["more"]
    assert last["scanned"] == 2 and not last["more"]
    exceptions = first["exceptions"] + last["exceptions"]
    assert len(exceptions) == 4 and all(row["reason"] == "snippet-only" for row in exceptions)
    assert first["eligible"] + last["eligible"] == 8


def test_cleanup_retries_without_deleting_live_original(client, local, owner, monkeypatch):
    from app.storage import Objects
    send(client, local, owner, key="first")
    send(client, local, owner, key="second")
    assert client.delete(local + "/1", headers=owner).is_success
    with monkeypatch.context() as fault:
        fault.setattr(Objects, "delete", Mock(side_effect=Unavailable))
        drain_cleanup()
    with SessionLocal.begin() as db:
        db.query(ObjectWork).one().due = datetime.utcnow()-timedelta(seconds=1)
    drain_cleanup()
    assert client.get(local + "/2/download", headers=owner).content == PDF
    with SessionLocal() as db:
        assert not db.query(ObjectWork).count()
