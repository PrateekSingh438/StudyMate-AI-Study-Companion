import json

import pytest

from app.database import SessionLocal
from app.models import Conversation, Message
from app.routers import chat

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
    answer, verification = chat.checked_answer("topic", [{}], "draft [S1]", None)
    assert answer == "revision [S1]" and verification["revised"]
    assert verification["verdict"] == expected
    assert chat.checked_answer("topic", [{}], "text [S9]", None)[1]["verdict"] != "pass"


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
