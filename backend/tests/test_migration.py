from importlib import import_module

import pytest
from sqlalchemy import create_engine, text

from app import database
from app.database import SessionLocal
from app.models import Chunk, Document, User
from app.services.ingest_service import recover

pytestmark = pytest.mark.fast


@pytest.mark.parametrize("duplicate", [False, True])
def test_adopt_legacy_database(tmp_path, monkeypatch, duplicate):
    engine = create_engine("sqlite:///" + (tmp_path / "legacy.db").as_posix())
    monkeypatch.setattr(database, "engine", engine)
    SessionLocal.configure(bind=engine)
    try:
        with engine.begin() as conn:
            import_module("migrations.versions.001_stabilize").baseline(conn)
            conn.execute(text("INSERT INTO users(id, email, hashed_password) VALUES(1,'test@example.org','unused')"))
            conn.execute(text("INSERT INTO knowledge_bases(id, owner_id, name) VALUES(1,1,'test')"))
            conn.execute(text("INSERT INTO documents(id, kb_id, filename, status) "
                              "VALUES(1,1,'sample.pdf','ready'),(2,1,'missing.pdf','ready')"))
            insert = text("INSERT INTO chunks(doc_id,kb_id,chunk_index,text) VALUES(1,1,0,'original')")
            conn.execute(insert)
            if duplicate:
                conn.execute(insert)
        if duplicate:
            with pytest.raises(RuntimeError, match="duplicate"):
                database.init_db()
            with engine.connect() as conn:
                assert conn.scalar(text("SELECT count(*) FROM chunks")) == 2
            return
        database.init_db()
        database.init_db()
        recover()
        with SessionLocal() as db:
            assert db.query(Chunk).one().text == "original"
            assert db.get(User, 1).session_version == 0
            assert db.get(Document, 1).status == "ready"
            assert db.get(Document, 2).status == "failed"
    finally:
        SessionLocal.configure(bind=None)
        engine.dispose()
