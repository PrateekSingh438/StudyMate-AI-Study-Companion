"""A run owns a single publication slot, including when the client retries."""
from datetime import datetime, timedelta, UTC

import pytest
from fastapi import HTTPException

from app.database import SessionLocal
from app.models import Conversation, Message, User, KnowledgeBase
from app.schemas import ChatRequest

pytestmark = [pytest.mark.fast, pytest.mark.contracts]


def test_admission_conflict_expiry_and_purge(course):
    from app.services import chat_runs as runs
    from app.models import ChatRun, Budget

    payload = ChatRequest(question="Explain BFS", request_id="one_request_1234")
    a = runs.admit(1, 0, course, payload)
    assert not a.graph
    with pytest.raises(HTTPException) as conflict:
        runs.admit(1, 0, course, payload.model_copy(update={"question": "DFS"}))
    assert conflict.value.status_code == 409
    assert runs.admit(1, 0, course, payload).status == "active"
    other = ChatRequest(question="DFS", conversation_id=a.scope.conversation_id)
    with pytest.raises(HTTPException) as busy:
        runs.admit(1, 0, course, other)
    assert busy.value.status_code == 409
    with SessionLocal.begin() as db:
        assert db.get(Budget, "generation:1").used == 1
        assert db.query(Conversation).count() == 1
        db.get(ChatRun, a.run_id).lease_until = datetime.now(UTC) - timedelta(seconds=1)
        db.get(KnowledgeBase, course).graph_enabled = True
    b = runs.admit(1, 0, course, other)
    assert b.graph
    assert runs.admit(1, 0, course, payload).status == "expired"
    with pytest.raises(HTTPException):
        runs.authorize(a)
    runs.finish(b, "cancelled")
    with pytest.raises(HTTPException):
        runs.authorize(b)
    with SessionLocal.begin() as db:
        db.delete(db.get(Conversation, a.scope.conversation_id))
    with SessionLocal() as db:
        assert not db.query(ChatRun).count() and not db.query(Message).count()


def test_disallow_revoked_session_and_foreign_course(course):
    from app.services import chat_runs as runs

    payload = ChatRequest(question="Hi")
    a = runs.admit(1, 0, course, payload)
    with SessionLocal.begin() as db:
        db.get(User, 1).session_version += 1
    with pytest.raises(HTTPException) as revoked:
        runs.authorize(a)
    assert revoked.value.status_code == 401
    with SessionLocal.begin() as db:
        db.get(User, 1).session_version = 0
        db.get(KnowledgeBase, course).owner_id = None
    with pytest.raises(HTTPException) as foreign:
        runs.authorize(a)
    assert foreign.value.status_code == 404


def test_reconcile_lost_commit_ack(course):
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError
    from app.services import chat_runs as runs

    payload = ChatRequest(question="Hi", run_id="acknowledgement1")
    turn = runs.admit(1, 0, course, payload)

    def lost_ack(_):
        raise OperationalError("synthetic", None, Exception("ack"))

    event.listen(SessionLocal, "after_commit", lost_ack, once=True)
    try:
        saved = runs.publish(turn, "Hi", "Hello", [], [], None, "conversational", {})
    finally:
        event.remove(SessionLocal, "after_commit", lost_ack)
    assert runs.replay(runs.admit(1, 0, course, payload))[0].id == saved
    with SessionLocal() as db:
        assert db.query(Message).count() == 2


def test_owner_scoped_key_and_expired_auth(course):
    from app.services import chat_runs as runs

    with SessionLocal.begin() as db:
        other = KnowledgeBase(name="Second", owner=User(email="second@example.org", hashed_password="x"))
        db.add(other)
        db.flush()
        second = other.id
    payload = ChatRequest(question="Hi", request_id="same_client_key1")
    first = runs.admit(1, 0, course, payload)
    other = runs.admit(2, 0, second, payload)
    assert first.run_id != other.run_id
    with pytest.raises(HTTPException) as expired:
        runs.admit(1, 0, course, payload, auth_expires=1)
    assert expired.value.status_code == 401


def test_retry_after_replacement_cannot_return_another_answer(course):
    from app.services import chat_runs as runs
    old = ChatRequest(question="Hi", run_id="regeneration_key")
    turn = runs.admit(1, 0, course, old)
    answer = runs.publish(turn, "Hi", "Hello", [], [], None, "conversational", {})
    body = ChatRequest(question="Hi", request_id="replacement_key1", regenerate=True,
                       target_id=answer, conversation_id=turn.scope.conversation_id)
    new = runs.admit(1, 0, course, body)
    saved = runs.publish(new, "Hi", "New", [], [], None, "conversational", {})
    assert runs.replay(runs.admit(1, 0, course, body))[0].id == saved
    with pytest.raises(HTTPException) as replaced:
        runs.replay(runs.admit(1, 0, course, old))
    assert replaced.value.status_code == 409
    with SessionLocal() as db:
        assert db.query(Message).count() == 2


def test_abandoned_worker_lease_cleanup(course):
    from app.models import ChatRun
    from app.services import chat_runs as runs
    turn = runs.admit(1, 0, course, ChatRequest(question="Hi"))
    fresh = runs.admit(1, 0, course, ChatRequest(question="Hi"))
    with SessionLocal.begin() as db:
        db.get(ChatRun, turn.run_id).lease_until = runs.now() - timedelta(seconds=1)
    runs.expire_abandoned()
    with SessionLocal() as db:
        assert db.get(ChatRun, turn.run_id).status == "expired"
        assert db.get(ChatRun, fresh.run_id).status == "active"
