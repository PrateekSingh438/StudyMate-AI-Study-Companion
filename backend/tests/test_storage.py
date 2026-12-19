import os
from pathlib import Path
from uuid import uuid4

import pytest

from app.config import settings
from app.database import SessionLocal
from app.models import Document, DocumentFile
from app.rag import store

pytestmark = pytest.mark.storage
PDF = (Path(__file__).parent / "fixtures/DS_notes.pdf").read_bytes()


@pytest.fixture
def local(course, monkeypatch):
    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(store, "embed", lambda texts: [[1.] + [0.] * 383 for _ in texts])
    return f"/kb/{course}/documents"


def send(client, url, owner, key="same", data=PDF):
    return client.post(url, headers={**owner, "Idempotency-Key": key}, files={"file": ("notes.pdf", data)})


def test_exclusive_verified_upload_and_delete(client, owner, local):
    from app.services.purge import drain_cleanup
    first = send(client, local, owner).json()
    assert send(client, local, owner).json()["id"] == first["id"]
    assert send(client, local, owner, data=PDF+b"x").status_code == 409
    url = f"{local}/{first['id']}"
    with SessionLocal() as db:
        doc = db.query(Document).one()
        assert doc.status == "ready" and doc.size_bytes == len(PDF) and doc.etag
        assert not db.query(DocumentFile).count()
        assert len(doc.object_key.split("/")) == 4 and "notes" not in doc.object_key
    assert client.get(url+"/download", headers=owner).content == PDF
    assert client.post(url+"/page/1", headers=owner, json={}).content.startswith(b"\x89PNG")
    assert client.post(url+"/retry", headers=owner).is_success
    assert client.delete(url, headers=owner).is_success
    assert client.get(url+"/download", headers=owner).status_code == 404
    assert send(client, local, owner).status_code == 409
    drain_cleanup()
    assert not any(p.is_file() for p in Path(settings.upload_dir).rglob("*"))


def test_limits_and_mismatch(client, owner, local, monkeypatch):
    monkeypatch.setattr(settings, "max_user_bytes", len(PDF))
    assert send(client, local, owner).is_success
    assert send(client, local, owner, key="second").status_code == 413
    path = next(p for p in Path(settings.upload_dir).rglob("*") if p.is_file())
    for damaged in (b"x", b"x"*len(PDF)):
        path.write_bytes(damaged)
        assert client.get(local+"/1/download", headers=owner).status_code == 503


@pytest.fixture
def azurite(monkeypatch):
    if not os.getenv("STUDYMATE_TEST_AZURITE"):
        pytest.skip("Start the loopback emulator")
    from app.storage.azure import container, queue
    monkeypatch.setattr(settings, "azurite", True)
    monkeypatch.setattr(settings, "blob_container", "test"+uuid4().hex)
    monkeypatch.setattr(settings, "queue_name", "test"+uuid4().hex)
    bucket, q = container(), queue()
    bucket.create_container()
    q.create_queue()
    try:
        yield bucket, q
    finally:
        bucket.delete_container()
        q.delete_queue()


def test_external_validation_before_reservation(client, owner, local):
    from app.models import ObjectWork
    assert send(client, local, owner, data=b"%PDF-invalid").status_code == 400
    with SessionLocal() as db:
        assert not db.query(Document).count() and not db.query(ObjectWork).count()


def test_azure_exclusive_etag(azurite):
    from app.storage import adapter, IntegrityFailure
    blob = adapter("azure")
    key = "/".join(uuid4().hex for _ in range(4))
    etag = blob.put(key, PDF, "application/pdf")
    assert blob.put(key, PDF, "application/pdf") == etag
    with pytest.raises(IntegrityFailure):
        blob.put(key, PDF+b"!", "application/pdf")
    assert blob.get(key, etag) == PDF
    blob.delete(key)
    blob.delete(key)
