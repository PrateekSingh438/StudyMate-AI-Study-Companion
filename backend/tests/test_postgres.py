"""Exercise real locks in a new random schema on a disposable loopback service."""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Event
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from app import database
from app.database import SessionLocal
from app.models import Chunk, Document, DocumentFile, KnowledgeBase, QuizAttempt, User
from app.rag import store
from app.ratelimit import charge
from app.services import ingest_service as ingest
from app.services.purge import purge_course, purge_document

pytestmark = pytest.mark.postgres


@pytest.fixture
def pg(monkeypatch, tmp_path):
    value = os.getenv("STUDYMATE_TEST_POSTGRES_URL")
    if not value:
        if os.getenv("CI"):
            pytest.fail("Postgres service missing")
        pytest.skip("Set STUDYMATE_TEST_POSTGRES_URL to a disposable loopback service")
    url = make_url(value)
    assert url.drivername == "postgresql" and url.host == "127.0.0.1"
    assert url.database == "studymate_test" and not url.query
    admin = create_engine(url)
    schema = "test_" + uuid4().hex
    with admin.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.execute(CreateSchema(schema))
    engine = create_engine(url, connect_args={"options": f"-csearch_path={schema},public"})
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(ingest.settings, "upload_dir", str(tmp_path))
    SessionLocal.configure(bind=engine)
    try:
        database.init_db()
        database.init_db()
        yield engine
    finally:
        SessionLocal.configure(bind=None)
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(DropSchema(schema, cascade=True))
        admin.dispose()


@pytest.fixture
def job(pg, monkeypatch):
    monkeypatch.setattr(store, "embed", lambda texts: [[1.] + [0.] * 383 for _ in texts])
    with SessionLocal.begin() as db:
        user = User(email="test@example.org", hashed_password="unused")
        kb = KnowledgeBase(name="A", owner=user)
        doc = Document(kb=kb, filename="demo.pdf")
        db.add(doc)
        db.flush()
        db.add(DocumentFile(doc_id=doc.id, kb_id=kb.id, content=ingest.DEMO + b"Binary trees have nodes. " * 32))
        db.add(QuizAttempt(kb_id=kb.id, user_id=user.id, score=1, total=1))
        return doc.id, doc.generation


@pytest.mark.parametrize("action", ["delete", "expire", "recover"])
def test_publication_race(job, action, monkeypatch):
    reached, release = Event(), Event()
    build = ingest.build_chunks

    def pause(*args):
        rows = build(*args)
        if not reached.is_set():
            reached.set()
            assert release.wait(15)
            rows[0].text = "first worker"
        return rows

    monkeypatch.setattr(ingest, "build_chunks", pause)
    with ThreadPoolExecutor(2) as pool:
        worker = pool.submit(ingest.ingest_document, *job)
        try:
            assert reached.wait(10)
            database.init_db()
            ingest.recover()
            with SessionLocal.begin() as db:
                doc = db.get(Document, job[0])
                assert doc.attempts == 1 and doc.status == "processing"
                if action == "delete":
                    purge_document(db, doc)
                if action == "expire":
                    doc.lease_until = datetime.utcnow() - timedelta(seconds=5)
            ingest.recover()
        finally:
            release.set()
        worker.result()
    ingest.ingest_document(*job)
    with SessionLocal.begin() as db:
        doc = db.get(Document, job[0])
        if action == "delete":
            assert doc is None and db.query(Chunk).count() == 0
        else:
            assert doc.status == "ready" and doc.num_chunks == db.query(Chunk).count()
            assert (db.query(Chunk).filter_by(text="first worker").count() == 1) == (action == "recover")
            monkeypatch.setattr(store, "embed_query", lambda q: [1.] + [0.] * 383)
            assert store.vector_search(doc.kb_id, "tree")
        purge_course(db, db.query(KnowledgeBase).one())
    with SessionLocal() as db:
        assert not any(db.query(m).count() for m in (Document, Chunk, DocumentFile, QuizAttempt))


def test_shared_counter(pg):
    def claim(i):
        try:
            charge(i, "test", 2, shared_limit=4)
            return True
        except HTTPException as exc:
            assert exc.status_code == 429
            return False

    with ThreadPoolExecutor(6) as pool:
        assert sum(pool.map(claim, [1] * 8)) == 2
        assert sum(pool.map(claim, range(2, 10))) == 2


@pytest.mark.retrieval
def test_filtered_versions(job, monkeypatch):
    monkeypatch.setattr(store, "embed_query", lambda q: [1.] + [0.] * 383)
    with SessionLocal.begin() as db:
        doc = db.get(Document, job[0])
        other = Document(kb=KnowledgeBase(name="Other"), filename="other.pdf")
        db.add(other)
        db.flush()
        for item in [doc, other]:
            db.add(Chunk(doc_id=item.id, kb_id=item.kb_id, text="Ω42", chunk_index=0,
                         chunk_uid=str(item.id), embedding=[1.] + [0.] * 383, doc_type="exam"))
        course = doc.kb_id
    assert len(store.keyword_search(course, "Ω42", doc_type="exam")) == 1
    ingest.ingest_document(*job)
    assert not store.keyword_search(course, "Ω42")
    assert not store.vector_search(course, "Ω42", doc_type="exam")
    assert store.vector_search(course, "trees")[0]["metadata"]["index_version"] == 2
    with SessionLocal.begin() as db:
        db.get(Document, job[0]).active_index = 1
    assert len(store.get_chunks(course)) == len(store.keyword_search(course, "Ω42")) == 1


@pytest.mark.retrieval
def test_filtered_ann_recall(pg, monkeypatch):
    """Seeded random vectors stress post-index filtering across two courses."""
    import numpy as np
    from sqlalchemy import select

    rng = np.random.default_rng(42)
    vectors = rng.normal(size=(2400, 384)).astype(np.float32)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    with SessionLocal.begin() as db:
        for start in (0, 1200):
            doc = Document(kb=KnowledgeBase(name=str(start)), filename="synthetic")
            db.add(doc)
            db.flush()
            for i in range(start, start + 1200):
                db.add(Chunk(doc_id=doc.id, kb_id=doc.kb_id, chunk_index=i, chunk_uid=str(i),
                             text="synthetic", embedding=vectors[i]))
        course = doc.kb_id
    queries = vectors[1200:1220]
    monkeypatch.setattr(store, "embed_query", lambda i: queries[i].tolist())
    raw, served = [], []
    with SessionLocal.begin() as db:
        db.execute(text("ANALYZE chunks"))
        db.execute(text("SET LOCAL enable_seqscan = off"))
        db.execute(text("SET LOCAL enable_sort = off"))
        for i, q in enumerate(queries):
            expected = set(np.argsort(-(vectors[1200:] @ q))[:40] + 1200)
            stmt = (select(Chunk.chunk_index).where(Chunk.kb_id == course)
                    .order_by(Chunk.embedding.cosine_distance(q)).limit(40))
            if i == 0:
                sql = str(stmt.compile(pg, compile_kwargs={"literal_binds": True}))
                plan = " ".join(db.scalars(text("EXPLAIN ANALYZE " + sql)))
                assert "chunks_embedding_hnsw" in plan
            raw.append(len(expected.intersection(db.scalars(stmt))) / 40)
            hits = store.vector_search(course, i, top_n=40)
            assert all(h["metadata"]["chunk_index"] >= 1200 for h in hits)
            served.append(len(expected.intersection(int(h["id"]) for h in hits)) / 40)
    print("Mean overlap@40, HNSW and served", np.mean(raw), np.mean(served))
    assert np.mean(served) >= 0.95


@pytest.mark.contracts
def test_chat_publication_interleavings(pg, monkeypatch):
    """100 two-writer races. A lost lease or a replay must never add a second pair."""
    from threading import Barrier
    from app.models import ChatRun, Message, Conversation
    from app.services import chat_runs as runs
    from app.schemas import ChatRequest

    with SessionLocal.begin() as db:
        user = User(email="owner@example.org", hashed_password="unused")
        course = KnowledgeBase(name="Synthetic", owner=user)
        db.add(course)
        db.flush()
        uid, kb = user.id, course.id
    # Isolate the lease race from the independently tested 20/minute quota.
    monkeypatch.setattr(runs, "charge_in", lambda *a: None)

    def race(a, b):
        barrier = Barrier(2)

        def enter(fn):
            barrier.wait(timeout=5)
            try:
                return fn()
            except HTTPException as exc:
                assert exc.status_code == 409
                return None

        return list(pool.map(enter, (a, b)))

    def publish():
        return runs.publish(turn, "Hi", "Hello", [], [], None, "conversational", {})

    with ThreadPoolExecutor(2) as pool:
        for i in range(100):
            body = ChatRequest(question="Hi", request_id=uuid4().hex)
            def start():
                return runs.admit(uid, 0, kb, body)

            admissions = race(start, start)
            assert sorted(a.status for a in admissions) == ["active", "new"]
            turn = next(a for a in admissions if a.status == "new")
            cid = turn.scope.conversation_id
            if i % 4 == 0:
                first, second = race(publish, publish)
                assert (first is None) != (second is None)
            elif i % 4 == 1:
                race(publish, lambda: runs.finish(turn, "cancelled"))
            elif i % 4 == 2:
                with SessionLocal.begin() as db:
                    db.get(ChatRun, turn.run_id).lease_until = runs.now() - timedelta(seconds=2)
                fresh = ChatRequest(question="Hi", conversation_id=cid)
                def replace():
                    return runs.admit(uid, 0, kb, fresh)
                stale, current = race(publish, replace)
                assert stale is None and current.status == "new"
                runs.finish(current, "cancelled")
            else:
                other = ChatRequest(question="Hi", conversation_id=cid)
                with pytest.raises(HTTPException) as busy:
                    runs.admit(uid, 0, kb, other)
                assert busy.value.status_code == 409
                publish()
                assert runs.replay(start())[0].content == "Hello"
            with SessionLocal() as db:
                run = db.get(ChatRun, turn.run_id)
                assert run.status in {"cancelled", "expired", "completed"}
                msgs = db.query(Message).filter_by(conversation_id=cid).order_by(Message.id)
                assert [m.role for m in msgs] == (["user", "assistant"] if run.status == "completed" else [])
        with SessionLocal() as db:
            assert db.query(Conversation).count() == 100


@pytest.mark.contracts
def test_provider_window_serializes_across_sessions(pg, monkeypatch):
    from app.ratelimit import reserve_provider, settings
    monkeypatch.setattr(settings, "provider_tpm", 600)
    def attempt(i):
        try:
            reserve_provider(100, now=100, hold=str(i), checking=200)
            return True
        except HTTPException as exc:
            assert exc.status_code == 429
            return False
    with ThreadPoolExecutor(6) as pool:
        assert sum(pool.map(attempt, range(8))) == 2


@pytest.mark.jobs
def test_hundred_ingestion_fences(job, monkeypatch):
    """Pause after embedding, change authority in a second transaction and redeliver."""
    from app.jobs.dispatch import enqueue
    from app.models import Outbox
    build = ingest.build_chunks
    published = 0

    for index in range(100):
        with SessionLocal.begin() as db:
            doc = db.query(Document).one()
            doc.status, doc.generation, doc.attempts = "processing", uuid4().hex, 0
            doc.claim = doc.lease_until = None
            item = enqueue(db, doc)
            key = (doc.id, doc.generation, item.id)
        action = index % 5

        def interleave(*args):
            rows = build(*args)
            rows[0].text = f"attempt-{index}"
            with SessionLocal.begin() as db:
                doc = db.get(Document, key[0])
                if action == 0:
                    doc.claim = uuid4().hex
                elif action == 1:
                    doc.lease_until = datetime.utcnow() - timedelta(seconds=1)
                elif action == 2:
                    doc.generation = uuid4().hex
                elif action == 3:
                    db.query(Outbox).one().owner = uuid4().hex
                else:
                    assert ingest.execute(*key) == 30
            return rows

        monkeypatch.setattr(ingest, "build_chunks", interleave)
        outcome = ingest.execute(*key)
        with SessionLocal() as db:
            found = db.query(Chunk).filter_by(text=f"attempt-{index}").count()
        assert found == int(action == 4)
        if found:
            assert outcome == 0 and ingest.execute(*key) == 0
            published += 1
        else:
            assert outcome is None
    assert published == 20
