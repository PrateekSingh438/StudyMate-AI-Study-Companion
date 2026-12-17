import asyncio
import json
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException
import pytest
from sqlalchemy import text

from app.agent import nodes
from app.config import settings
from app.database import SessionLocal
from app.models import ChatRun, Chunk, Document, KnowledgeBase, Message, User
from app.rag import retriever, store, llm
from app.routers.chat import _stream
from app.schemas import ChatRequest
from app.services import chat_runs as runs
from test_postgres import pg, job

class WorkerLost(BaseException):
    pass


pytestmark = [pytest.mark.resume, pytest.mark.postgres]


@pytest.fixture
def paused(job, pg, monkeypatch):
    from app.agent import checkpoints
    with pg.connect() as conn:
        schema = conn.scalar(text("select current_schema()"))
    url = pg.url.render_as_string(hide_password=False) + "?options=-csearch_path%3D" + schema + ",public"
    monkeypatch.setattr(settings, "checkpoint_url", url)
    with SessionLocal.begin() as db:
        kb = db.get(KnowledgeBase, 1)
        kb.graph_enabled = kb.multi_hop = True
        doc = db.get(Document, job[0])
        doc.status = "ready"
        db.add(Chunk(kb_id=1, doc_id=doc.id, chunk_index=0, page=1,
                     source_file=doc.filename, text="Trees and graphs have nodes.", doc_type="notes"))
    calls = []
    def lookup(*args, **kwargs):
        calls.append("lookup")
        return store.get_chunks(1)
    monkeypatch.setattr(retriever, "retrieve", lookup)
    def stream(*a, **kw):
        calls.append("draft")
        yield "Trees and graphs have nodes [S1]."
    monkeypatch.setattr(nodes, "chat_stream", stream)
    monkeypatch.setattr(nodes, "self_check", lambda *a: dict(verdict="pass", unsupported=[]))
    body = ChatRequest(question="Compare trees and graphs", request_id=uuid4().hex, stream_version=2)
    turn = runs.admit(1, 0, 1, body)
    assert turn.thread_id
    yield turn, body, calls
    checkpoints.pool(url).close()
    checkpoints.pool.cache_clear()


async def connected():
    return False


async def drain(turn, question, recovery=None):
    return [json.loads(f[6:]) async for f in _stream(SimpleNamespace(is_disconnected=connected),
            turn, turn.run_id, question, llm.DEFAULT_MODEL, True, recovery)]


@pytest.mark.parametrize("boundary", ["plan", "facet", "merge", "draft", "validate", "verify", "exam"])
def test_restart(paused, monkeypatch, boundary):
    from app.agent.checkpoints import Saver, pool, resume
    turn, body, calls = paused
    original = Saver.save
    def crash(self, name, *args):
        original(self, name, *args)
        if name == boundary:
            raise WorkerLost()
    with monkeypatch.context() as patch:
        patch.setattr(Saver, "save", crash)
        with pytest.raises(WorkerLost):
            asyncio.run(drain(turn, body.question))
    pool(settings.checkpoint_url).close()
    pool.cache_clear()
    # A hard process loss has no disconnect cleanup. Advance the SQL lease.
    with SessionLocal.begin() as db:
        db.get(ChatRun, turn.run_id).lease_until = runs.now()
    new, data = resume(1, 0, turn.run_id, None)
    with pytest.raises(HTTPException):
        runs.authorize(turn)
    frames = asyncio.run(drain(new, body.question, data))
    assert frames[-1]["type"] == "done", frames
    assert calls == ["lookup", "lookup", "draft"]
    with SessionLocal() as db:
        assert db.query(Message).count() == 2
        assert json.loads(db.get(ChatRun, turn.run_id).usage)["searches"] == 2
        assert not db.scalar(text("select count(*) from graph_checkpoints"))
    with pytest.raises(HTTPException):
        resume(1, 0, turn.run_id, None)


@pytest.mark.parametrize("change", ["owner", "revoke", "source", "corrupt", "expire", "cancel"])
def test_blocked(paused, change):
    from app.agent.checkpoints import resume
    turn, _, _ = paused
    with SessionLocal.begin() as db:
        row = db.get(ChatRun, turn.run_id)
        row.status = "cancelled" if change == "cancel" else "expired"
        if change == "revoke":
            db.get(User, 1).session_version += 1
        if change == "source":
            db.query(Document).one().active_index += 1
        if change == "corrupt":
            db.execute(text("update graph_checkpoints set payload='broken'"))
        if change == "expire":
            db.execute(text("update graph_checkpoints set expires=now() - interval '1 hour'"))
    with pytest.raises(HTTPException):
        resume(2 if change == "owner" else 1, int(change == "revoke"), turn.run_id, None)


def test_uncertain_charge_and_interruption(paused):
    from app.agent.budgets import Budget
    from app.agent.checkpoints import Saver, resume
    turn, body, calls = paused
    c = nodes.Context(turn, body.question, llm.DEFAULT_MODEL, Budget(True), lambda _: None)
    saver = Saver(c, None)
    c.budget.reserve(750, 1100, True)
    with SessionLocal.begin() as db:
        blob = bytes(db.scalar(text("SELECT payload FROM graph_checkpoints")))
        assert body.question.encode() not in blob
        db.get(ChatRun, turn.run_id).lease_until = runs.now()
    new, data = resume(1, 0, turn.run_id, None)
    assert data["usage"]["tokens"] == 1850 and data["usage"]["calls"] == 1
    assert 0 < new.remaining <= 47
    with pytest.raises(HTTPException):
        saver.debit()
    with pytest.raises(HTTPException):
        resume(1, 0, turn.run_id, None)
    with SessionLocal.begin() as db:
        from app.models import Conversation
        db.delete(db.get(Conversation, turn.scope.conversation_id))
    with SessionLocal() as db:
        assert not db.scalar(text("SELECT count(*) FROM graph_checkpoints"))


def test_disconnect_does_not_replay_automatically(paused):
    from app.agent.checkpoints import resume
    turn, body, calls = paused
    async def disconnect():
        async def gone():
            return True
        return [f async for f in _stream(SimpleNamespace(is_disconnected=gone), turn, turn.run_id,
                                         body.question, llm.DEFAULT_MODEL, True)]
    assert len(asyncio.run(disconnect())) == 1
    with SessionLocal() as db:
        assert runs.snapshot(db.get(User, 1), turn.run_id)["resumable"]
        assert not db.query(Message).count()
    new, data = resume(1, 0, turn.run_id, None)
    assert asyncio.run(drain(new, body.question, data))[-1]["type"] == "done"
