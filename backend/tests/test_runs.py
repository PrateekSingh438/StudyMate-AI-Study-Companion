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
