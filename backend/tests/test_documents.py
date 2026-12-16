from pathlib import Path

import pytest
from sqlalchemy import event

from app import database
from app.database import SessionLocal
from app.models import Chunk, Document, DocumentFile, QuizAttempt
from app.rag import store
from app.services import ingest_service as ingest

pytestmark = pytest.mark.fast


@pytest.fixture
def upload(client, owner, course, monkeypatch):
    monkeypatch.setattr(store, "embed", lambda texts: [[1.] + [0.] * 383 for _ in texts])

    def send(data=None):
        content = data if data is not None else (Path(__file__).parent / "fixtures/DS_notes.pdf").read_bytes()
        return client.post(f"/kb/{course}/documents", headers=owner, files={"file": ("notes.pdf", content)})

    return send


def test_render_retry_and_purge(upload, client, owner, course):
    doc = upload().json()
    url = f"/kb/{course}/documents/{doc['id']}"
    with SessionLocal.begin() as db:
        assert db.get(Document, doc["id"]).status == "ready"
        db.add(QuizAttempt(kb_id=course, user_id=1, score=1, total=1))
    preview = client.post(url + "/page/1", headers=owner, json={"snippet": "binary search tree"})
    assert preview.content.startswith(b"\x89PNG")
    assert client.post(url + "/retry", headers=owner).is_success
    with SessionLocal() as db:
        assert db.query(Chunk).count() == db.get(Document, doc["id"]).num_chunks > 0
    assert client.delete(f"/kb/{course}", headers=owner).is_success
    with SessionLocal() as db:
        assert not any(db.query(m).count() for m in (Chunk, DocumentFile, Document, QuizAttempt))


def test_upload_rolls_back_on_file_failure(upload):
    @event.listens_for(database.engine, "before_cursor_execute")
    def fail(conn, cursor, sql, params, context, many):
        if sql.startswith("INSERT INTO document_files"):
            raise RuntimeError("simulated failure")

    with pytest.raises(RuntimeError, match="simulated failure"):
        upload(b"%PDF-test")
    with SessionLocal() as db:
        assert db.query(Document).count() == 0


def test_invalid_files(upload):
    assert upload(b"not a pdf").status_code == 400
    doc_id = upload(b"%PDF-corrupt").json()["id"]
    with SessionLocal() as db:
        assert db.get(Document, doc_id).status == "failed"


def test_other_user_denied(client, course, owner):
    token = client.post("/auth/register", json={"email": "other@example.org",
                                                "password": "other-password"}).json()["access_token"]
    headers = {"Authorization": "Bearer " + token}
    for path in ("", "/documents", "/study-insights", "/exam-analysis"):
        assert client.get(f"/kb/{course}" + path, headers=headers).status_code == 404
    assert client.delete(f"/kb/{course}", headers=headers).status_code == 404
    assert client.post(f"/chat/{course}", headers=headers, json={"question": "Hi"}).status_code == 404
    assert client.get(f"/kb/{course}", headers=owner).is_success


def test_failed_publication_retains_previous_chunks(upload, client, owner, course, monkeypatch):
    doc_id = upload().json()["id"]
    with SessionLocal() as db:
        original = [c.text for c in db.query(Chunk)]
    assert original

    def duplicate(*args):
        row = dict(doc_id=doc_id, kb_id=course, chunk_index=0, text="wrong")
        return [Chunk(**row), Chunk(**row)]

    monkeypatch.setattr(ingest, "build_chunks", duplicate)
    client.post(f"/kb/{course}/documents/{doc_id}/retry", headers=owner)
    with SessionLocal() as db:
        assert db.get(Document, doc_id).status == "failed"
        assert [c.text for c in db.query(Chunk)] == original


def test_oversized_upload(upload, monkeypatch):
    monkeypatch.setattr(ingest.settings, "max_upload_mb", 1)
    assert upload(b"%PDF-" + b"a" * 1100000).status_code == 413
    assert upload(b"%PDF-" + b"a" * 1048576).status_code == 413


def test_page_and_ocr_limits(tmp_path, monkeypatch):
    from app.rag import loader
    from pypdf import PdfWriter

    path = tmp_path / "blank.pdf"
    pdf = PdfWriter()
    pdf.add_blank_page(100, 100)
    pdf.add_blank_page(100, 100)
    pdf.write(path)
    monkeypatch.setattr(loader.settings, "max_ocr_pages", 1)
    monkeypatch.setattr(loader, "_ocr_pages", lambda path, numbers: {n: "scanned" for n in numbers})
    pages, skipped = loader.extract_pages(str(path))
    assert pages[0]["text"] == "scanned" and skipped == 1
    monkeypatch.setattr(loader.settings, "max_pages", 1)
    with pytest.raises(ValueError):
        loader.extract_pages(str(path))
