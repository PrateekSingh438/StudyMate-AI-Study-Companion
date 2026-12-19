"""Replay through the HTTP boundary with synthetic SQL evidence and a local provider."""
import json
import random
from types import SimpleNamespace as Obj
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.database import SessionLocal
from app.models import ChatRun, Chunk, Document, KnowledgeBase, Message, User
from app.rag import llm, retriever, store
from app.rag.generator import NOT_FOUND_ANSWER

pytestmark = [pytest.mark.fast, pytest.mark.agent, pytest.mark.contracts]


def events(client, owner, course, **body):
    response = client.post(f"/chat/{course}", headers=owner, json=body)
    assert response.status_code == 200, response.text
    assert response.text.endswith("\n\n")
    return [json.loads(line.removeprefix("data: ")) for line in response.text.strip().split("\n\n")]


def flag(course, value):
    with SessionLocal.begin() as db:
        db.get(KnowledgeBase, course).graph_enabled = value


@pytest.fixture
def evidence(course, monkeypatch):
    with SessionLocal.begin() as db:
        doc = Document(kb_id=course, filename="notes.pdf", status="ready")
        db.add(doc)
        db.flush()
        db.add(Chunk(doc_id=doc.id, kb_id=course, chunk_index=0, source_file=doc.filename,
                     text="Trees have nodes.", doc_type="notes", page=7))
    hits = store.get_chunks(course)
    def search(kb, query, **kw):
        assert kb == course and kw["top_n"] <= 40 and kw["top_k"] <= 5
        return [] if kw.get("doc_type") == "exam" or "absent" in query else hits
    monkeypatch.setattr(retriever, "retrieve", search)
    return hits


def test_v1_duplicate_replay_and_digest(client, owner, course, monkeypatch):
    from app.agent import nodes as chat
    calls = []
    def stream(*args, **kwargs):
        calls.append(1)
        yield "Welcome"
    monkeypatch.setattr(chat, "chat_stream", stream)
    body = dict(question="Hi", run_id=uuid4().hex)
    first = events(client, owner, course, **body)
    assert [x["type"] for x in first] == ["token", "done"]
    assert first[-1]["run_id"] == body["run_id"]
    assert events(client, owner, course, **body) == first
    assert calls == [1]
    body["question"] = "Changed"
    assert client.post(f"/chat/{course}", headers=owner, json=body).status_code == 409
    with SessionLocal() as db:
        assert db.query(Message).count() == 2


def test_failed_optional_rewrite_returns_no_evidence(client, owner, course, monkeypatch):
    from app.agent import nodes

    monkeypatch.setattr(retriever, "retrieve", lambda *args, **kwargs: [])

    def unavailable(*args, **kwargs):
        raise llm.ProviderError()

    monkeypatch.setattr(nodes, "chat", unavailable)
    result = events(client, owner, course, question="What are skills?")
    assert result[-1]["type"] == "done"
    assert result[-1]["citations"] == []
    assert "".join(event["content"] for event in result if event["type"] == "token") == NOT_FOUND_ANSWER


def test_closed_tools_and_dag():
    from app.agent.tools import Plan, Search
    for bad in [
        [{"id": "a", "operation": "shell"}],
        [{"id": "a", "depends_on": ["b"]}, {"id": "b", "depends_on": ["a"]}],
        [{"id": "a", "depends_on": ["a"]}],
        [{"id": "a", "depends_on": ["unknown"]}],
        [{"id": "a"}, {"id": "a"}],
        [{"id": "a"}, {"id": "b", "depends_on": ["a"]}, {"id": "c", "depends_on": ["b"]}],
        [{"id": str(i)} for i in range(4)],
    ]:
        with pytest.raises(ValidationError):
            Plan(tasks=bad)
    for opts in (dict(kb_id=2), dict(user_id=1), dict(url="external"), dict(k=6),
                 dict(k="3"), dict(query="x"*513)):
        with pytest.raises(ValidationError):
            Search(**{"query": "test", **opts})


def test_seeded_offline_parity(client, owner, course, evidence, monkeypatch):
    monkeypatch.setattr(llm.settings, "provider_rpm", 30)
    rng = random.Random(438)
    calls = []
    class Stream(list):
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass

    def create(**kw):
        calls.append(kw["max_completion_tokens"])
        usage = Obj(prompt_tokens=100, completion_tokens=12)
        if kw["stream"]:
            reply = "Hello" if calls[-1] == 400 else "Nodes [S1]"
            return Stream([Obj(choices=[Obj(delta=Obj(content=reply), finish_reason="stop")],
                               x_groq=Obj(usage=usage))])
        reply = 'absent again' if calls[-1] == 60 else '{"verdict":"pass","unsupported":[]}'
        return Obj(choices=[Obj(finish_reason="stop", message=Obj(content=reply))], usage=usage)

    monkeypatch.setattr(llm, "_client", lambda: Obj(chat=Obj(completions=Obj(create=create))))
    cases = [("Hi", [400], "Hello"), ("Explain trees", [1100, 300], "Nodes [S1]"),
             ("absent", [60], NOT_FOUND_ANSWER), ("Recap our chat!", [400], "Hello"),
             ("What are nodes?", [1100, 300], "Nodes [S1]")]
    rng.shuffle(cases)
    for question, expected, answer in cases:
        pair = []
        for graph in rng.sample([False, True], 2):
            flag(course, graph)
            calls.clear()
            result = events(client, owner, course, question=question, request_id=uuid4().hex)
            assert result[0] == dict(type="token", content=answer)
            assert result[-1]["type"] == "done" and len(result) == 2
            assert calls == expected
            with SessionLocal() as db:
                run = db.query(ChatRun).filter_by(conversation_id=result[-1]["conversation_id"]).one()
                assert run.graph == graph and run.status == "completed"
                usage = json.loads(run.usage)
                assert usage["calls"] == len(expected)
                assert usage.get("plan", 0) == 0
            pair.append({k:v for k,v in result[-1].items() if k not in {"conversation_id","run_id","message_id"}})
        assert pair[0] == pair[1]


@pytest.mark.parametrize("change", ["cancel", "revoke", "document"])
def test_lost_scope(client, owner, course, evidence, monkeypatch, change):
    from app.agent import nodes as chat
    flag(course, True)
    def stream(*a, **kw):
        yield "draft"
        with SessionLocal.begin() as db:
            if change == "cancel":
                db.query(ChatRun).one().status = "cancelled"
            elif change == "revoke":
                db.get(User, 1).session_version += 1
            else:
                db.query(Document).one().active_index += 1
        yield "private"
    monkeypatch.setattr(chat, "chat_stream", stream)
    result = events(client, owner, course, question="Explain trees")
    assert result[-1]["type"] == "error" and "private" not in str(result)
    with SessionLocal() as db:
        assert db.query(Message).count() == 0
        assert db.query(ChatRun).one().status == ("cancelled" if change == "cancel" else "failed")


@pytest.mark.parametrize("destination", ["route", "unknown_tool"])
def test_graph_stops_on_bad_transitions(client, owner, course, monkeypatch, destination):
    from app.agent.nodes import NODES
    flag(course, True)
    count = []
    def broken(_):
        count.append(1)
        return dict(next_node=destination)
    monkeypatch.setitem(NODES, "route", broken)
    assert events(client, owner, course, question="Hi")[-1]["type"] == "error"
    assert len(count) == (16 if destination == "route" else 1)
    with SessionLocal() as db:
        assert db.query(ChatRun).one().status == "failed"
        assert not db.query(Message).count()


def test_disconnect_expires_worker(course, monkeypatch):
    import asyncio
    from app.agent import nodes
    from app.routers.chat import _stream
    from app.services.chat_runs import admit
    from app.schemas import ChatRequest

    async def disconnected():
        return True

    async def drain():
        return [frame async for frame in _stream(Obj(is_disconnected=disconnected), turn,
                                                 turn.request_id, "Hi", llm.DEFAULT_MODEL)]
    flag(course, True)
    turn = admit(1, 0, course, ChatRequest(question="Hi"))
    flag(course, False)
    assert turn.graph
    monkeypatch.setattr(nodes, "chat_stream", lambda *a, **kw: iter(["Hi"]))
    assert asyncio.run(drain()) == []
    with SessionLocal() as db:
        assert db.get(ChatRun, turn.run_id).status == "cancelled"
        assert db.query(Message).count() == 0


def test_reject_wrong_evidence_before_provider(client, owner, course, evidence, monkeypatch):
    from app.agent import nodes
    flag(course, True)
    evidence[0]["text"] = "Another course"
    monkeypatch.setattr(nodes, "chat_stream", lambda *a, **kw: pytest.fail("unauthorized dispatch"))
    assert events(client, owner, course, question="Explain trees")[0]["type"] == "error"


def test_failed_revision_replaced_with_refusal(client, owner, course, evidence, monkeypatch):
    from app.agent import nodes
    flag(course, True)
    calls = []
    def fail(answer, hits):
        calls.append(answer)
        return dict(verdict="fail", unsupported=["wrong"])
    monkeypatch.setattr(nodes, "chat_stream", lambda *a, **kw: iter(["draft [S1]"]))
    monkeypatch.setattr(nodes, "self_check", fail)
    monkeypatch.setattr(nodes, "revise_answer", lambda *a, **kw: "revision [S1]")
    result = events(client, owner, course, question="Explain trees")
    assert calls == ["draft [S1]", "revision [S1]"]
    assert result[-1]["content"] == NOT_FOUND_ANSWER
    with SessionLocal() as db:
        assert db.query(Message).filter_by(role="assistant").one().content == NOT_FOUND_ANSWER


def test_optional_verifier_timeout_preserves_unverified_answer(client, owner, course, evidence, monkeypatch):
    import time
    from app.agent import nodes
    from app.agent.budgets import STAGES

    monkeypatch.setitem(STAGES, "verify", (.05, 300))
    monkeypatch.setattr(nodes, "chat_stream", lambda *a, **kw: iter(["Trees have nodes [S1]"]))

    def slow_check(*args, **kwargs):
        time.sleep(.2)
        return dict(verdict="pass", unsupported=[])

    monkeypatch.setattr(nodes, "self_check", slow_check)
    result = events(client, owner, course, question="Explain trees")
    assert result[-1]["type"] == "done"
    assert result[-1]["citations"][0]["tag"] == "S1"
    assert result[-1]["verification"]["verdict"] == "unavailable"
    with SessionLocal() as db:
        answer = db.query(Message).filter_by(role="assistant").one()
        assert answer.content == "Trees have nodes [S1]"
        assert json.loads(answer.verification)["verdict"] == "unavailable"


def test_no_retry_after_revocation(client, owner, course, monkeypatch):
    attempts = []
    def fail(**kw):
        attempts.append(1)
        with SessionLocal.begin() as db:
            db.get(User, 1).session_version += 1
        raise TimeoutError()
    monkeypatch.setattr(llm, "_client", lambda: Obj(chat=Obj(completions=Obj(create=fail))))
    assert events(client, owner, course, question="Hi")[-1]["type"] == "error"
    assert len(attempts) == 1


def test_explicit_filters_and_clarification(client, owner, course, evidence, monkeypatch):
    from app.agent import nodes
    flag(course, True)
    seen = []
    def scoped(kb, query, **kwargs):
        seen.append(kwargs["doc_type"])
        return evidence

    monkeypatch.setattr(retriever, "retrieve", scoped)
    monkeypatch.setattr(nodes, "chat_stream", lambda *a, **kw: iter(["Trees ", "have ", "nodes [S1]"]))
    monkeypatch.setattr(nodes, "self_check", lambda *a: dict(verdict="pass", unsupported=[]))
    result = events(client, owner, course, question="Explain that")
    assert "Which topic" in result[0]["content"] and not seen
    result = events(client, owner, course, question="Explain trees using only my notes")
    assert "".join(x["content"] for x in result[:-1]) == "Trees have nodes [S1]"
    assert seen == ["notes"] and result[-1]["exam_links"] == []
    with SessionLocal.begin() as db:
        db.query(Chunk).one().doc_type = "exam"
    evidence[0]["metadata"]["doc_type"] = "exam"
    result = events(client, owner, course, question="Explain trees using exam papers only")
    assert seen == ["notes", "exam"] and len(result[-1]["exam_links"]) == 1
