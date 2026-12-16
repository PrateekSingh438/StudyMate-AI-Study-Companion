import pytest

pytestmark = pytest.mark.fast


def test_provider_defaults_and_old_preferences():
    from app.rag.llm import resolve_model

    assert resolve_model(None) == "openai/gpt-oss-20b"
    assert resolve_model("llama-3.1-8b-instant") == "openai/gpt-oss-20b"


@pytest.mark.parametrize("raw", ['{}', '{"verdict":"fail","unsupported":[]}',
                                 '{"verdict":"pass","unsupported":["missing"]}'])
def test_incomplete_checks_cannot_pass(monkeypatch, raw):
    from app.rag import verifier

    monkeypatch.setattr(verifier, "chat", lambda *a, **kw: raw)
    assert verifier.self_check("test", [{"text": "source"}])["verdict"] != "pass"


def test_default_secret_is_rejected(monkeypatch):
    from app import main

    monkeypatch.setattr(main.settings, "secret_key", "change-me-in-prod")
    with pytest.raises(RuntimeError):
        main._check_secret_key()


def test_retry_does_not_start_another_worker(client, owner, course, monkeypatch):
    from app.database import SessionLocal
    from app.models import Document, DocumentFile
    from app.routers import documents

    monkeypatch.setattr(documents, "ingest_document", lambda *args: pytest.fail("Duplicate job"))
    with SessionLocal.begin() as db:
        doc = Document(kb_id=course, filename="input.pdf", status="processing")
        db.add(doc)
        db.flush()
        doc_id = doc.id
        db.add(DocumentFile(doc_id=doc_id, kb_id=course, content=b"%PDF-"))
    response = client.post(f"/kb/{course}/documents/{doc_id}/retry", headers=owner)
    assert response.status_code == 409


def test_delete_rolls_back_chunk_cleanup_on_failure(client, owner, course, monkeypatch):
    from sqlalchemy import event
    from app.database import SessionLocal, engine
    from app.models import Chunk, Document

    with SessionLocal.begin() as db:
        doc = Document(kb_id=course, filename="input.pdf", status="ready")
        db.add(doc)
        db.flush()
        doc_id = doc.id
        db.add(Chunk(doc_id=doc_id, kb_id=course, chunk_index=0, text="original"))

    @event.listens_for(engine, "before_cursor_execute")
    def simulate_failure(conn, cursor, sql, params, context, many):
        if sql.startswith("DELETE FROM documents"):
            raise RuntimeError("Synthetic write failure")

    with pytest.raises(RuntimeError, match="Synthetic write failure"):
        client.delete(f"/kb/{course}/documents/{doc_id}", headers=owner)
    with SessionLocal() as db:
        assert db.query(Chunk).filter_by(doc_id=doc_id).count() == 1
