import json

import pytest

from app.database import SessionLocal
from app.models import Conversation, Message
from app.agent import nodes as chat

pytestmark = pytest.mark.fast


def send(client, owner, course, **params):
    response = client.post(f"/chat/{course}", headers=owner, json={"question": "Hi", **params})
    assert response.status_code == 200, response.text
    return json.loads(response.text.strip().split("data: ")[-1])


def test_stream_failures_and_successful_replacement(client, owner, course, monkeypatch):
    monkeypatch.setattr(chat, "chat_stream", lambda *a, **kw: iter(["Original"]))
    result = send(client, owner, course)
    assert result["type"] == "done"
    args = dict(conversation_id=result["conversation_id"], target_id=result["message_id"], regenerate=True)

    def interrupted(*a, **kw):
        yield "partial"
        raise RuntimeError("PRIVATE MARKER")

    monkeypatch.setattr(chat, "chat_stream", interrupted)
    error = send(client, owner, course, **args)
    assert error["type"] == "error" and "PRIVATE" not in str(error)
    with SessionLocal() as db:
        assert db.query(Message).filter_by(role="assistant").one().content == "Original"
    monkeypatch.setattr(chat, "chat_stream", lambda *a, **kw: iter(["Replacement"]))
    result = send(client, owner, course, **args)
    assert result["message_id"] != args["target_id"]
    assert client.post(f"/chat/{course}", headers=owner, json={"question": "Hi", **args}).status_code == 409
    with SessionLocal() as db:
        assert db.query(Message).filter_by(role="assistant").one().content == "Replacement"


def test_invalid_turns(client, owner, course):
    for body, status in [({"question": " "}, 422), ({"question": "Hi", "model": "bad"}, 422),
                         ({"question": "Hi", "conversation_id": 12345}, 404),
                         ({"question": "Hi", "regenerate": "false"}, 422)]:
        assert client.post(f"/chat/{course}", headers=owner, json=body).status_code == status
    with SessionLocal() as db:
        assert db.query(Conversation).count() == 0


@pytest.mark.parametrize("second,expected", [("fail", "fail"), ("pass", "pass"), (None, "unavailable")])
def test_recheck(monkeypatch, second, expected):
    def verify(answer, hits):
        if answer.startswith("draft"):
            return {"verdict": "fail", "unsupported": ["incorrect"]}
        if not second:
            raise TimeoutError()
        return {"verdict": second, "unsupported": []}

    monkeypatch.setattr(chat, "self_check", verify)
    monkeypatch.setattr(chat, "revise_answer", lambda *a, **kw: "revision [S1]")
    from app.agent.budgets import Budget
    c = chat.Context(None, "topic", None, Budget(), None, hits=[{"metadata": {"source_file": "a"}, "text": "a"}],
                     answer="draft [S1]")
    assert chat.verify(c)["next_node"] == "revise"
    assert chat.revise(c)["next_node"] == "validate"
    assert chat.validate(c)["next_node"] == "verify"
    chat.verify(c)
    answer, verification = c.answer, c.verification
    assert answer == "revision [S1]" and verification["revised"]
    assert verification["verdict"] == expected
    c.answer = "text [S9]"
    assert chat.validate(c)["next_node"] == "safe" and c.verification["verdict"] != "pass"


def test_conversation_changed_midstream(client, owner, course, monkeypatch):
    monkeypatch.setattr(chat, "chat_stream", lambda *a, **kw: iter(["Original"]))
    result = send(client, owner, course)

    def changed(*a, **kw):
        yield "partial"
        with SessionLocal.begin() as db:
            db.add(Message(conversation_id=result["conversation_id"], role="assistant", content="another tab"))

    monkeypatch.setattr(chat, "chat_stream", changed)
    error = send(client, owner, course, conversation_id=result["conversation_id"],
                 target_id=result["message_id"], regenerate=True)
    assert error["type"] == "error"
    with SessionLocal() as db:
        assert db.get(Message, result["message_id"]).content == "Original"


def test_insights_cache_scoped_to_document_version(client, owner, course, monkeypatch):
    from app.routers import insights
    from app.models import Document

    calls = []
    monkeypatch.setattr(insights, "analyze_exams", lambda key: calls.append(key))
    for _ in range(2):
        assert client.get(f"/kb/{course}/exam-analysis", headers=owner).is_success
    assert calls == [course]
    with SessionLocal.begin() as db:
        db.add(Document(filename="exam.pdf", kb_id=course))
    assert client.get(f"/kb/{course}/exam-analysis", headers=owner).is_success
    assert calls == [course, course]


@pytest.mark.retrieval
def test_evidence_reload(client, owner, course, monkeypatch):
    from app.models import Chunk, Document
    from app.rag import store
    from app.services.purge import purge_document

    with SessionLocal.begin() as db:
        doc = Document(kb_id=course, filename="exam.pdf")
        db.add(doc)
        db.flush()
        doc_id = doc.id
        db.add(Chunk(doc_id=doc.id, kb_id=course, chunk_index=0, source_file=doc.filename,
                     text="Nodes", doc_type="exam", page=7))
    hits = store.get_chunks(course)
    monkeypatch.setattr("app.rag.retriever.retrieve", lambda *a, **kw: hits)
    monkeypatch.setattr(chat, "chat_stream", lambda *a, **kw: iter(["Nodes [S1]"]))
    monkeypatch.setattr(chat, "self_check", lambda *a: dict(verdict="pass", unsupported=[]))
    done = send(client, owner, course, question="Explain trees")
    url = f"/chat/conversations/{done['conversation_id']}"
    saved = client.get(url, headers=owner).json()["messages"][-1]
    for field in ("citations", "exam_links"):
        assert saved[field] == done[field]
        assert saved[field][0]["page"] == 7 and saved[field][0]["available"]
    assert saved["verification"]["verdict"] == "pass"
    token = client.post("/auth/register", json=dict(email="other@example.org",
                        password="different-password")).json()["access_token"]
    assert client.get(url, headers={"Authorization": "Bearer " + token}).status_code == 404
    with SessionLocal.begin() as db:
        purge_document(db, db.get(Document, doc_id))
    saved = client.get(url, headers=owner).json()["messages"][-1]
    assert not saved["exam_links"][0]["available"]
    assert saved["verification"]["verdict"] == "unavailable"


@pytest.mark.retrieval
def test_legacy_demo_snippet(client, owner, course):
    with SessionLocal.begin() as db:
        conv = Conversation(kb_id=course)
        db.add(conv)
        db.flush()
        cid = conv.id
        db.add(Message(conversation_id=cid, role="assistant", content="old [S1]",
                       citations=json.dumps([dict(tag="S1", snippet="demo", page=1)]),
                       verification=json.dumps(dict(verdict="pass", revised=True))))
    saved = client.get(f"/chat/conversations/{cid}", headers=owner).json()["messages"][0]
    assert saved["citations"][0]["snippet"] == "demo"
    assert not saved["citations"][0]["available"] and saved["exam_links"] == []
    assert saved["verification"]["verdict"] == "unavailable"
