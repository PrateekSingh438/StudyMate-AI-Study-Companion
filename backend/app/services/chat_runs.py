"""SQL is the sole authority for admission, cancellation and publication."""
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from time import monotonic, time
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError

from ..auth import owned_kb
from ..database import SessionLocal
from ..models import ChatRun, Conversation, Document, Message, User
from ..ratelimit import charge_in, provider_admission, release_check
from ..schemas import ChatRequest
from .evidence import history_message, validate_sources

# The database lease outlives the agent's own deadline by this many seconds, so a
# turn that finishes inside its budget can always publish.
_LEASE_MARGIN = 5


def turn_seconds(complex_turn):
    """The agent's wall-clock budget. The lease and publication deadline follow it."""
    from ..agent.budgets import COMPLEX, SIMPLE
    return (COMPLEX if complex_turn else SIMPLE)["seconds"]


@dataclass(frozen=True)
class Scope:
    owner_id: int
    auth_version: int
    kb_id: int
    conversation_id: int
    course_version: str
    auth_expires: int | None = None


@dataclass(frozen=True)
class Turn:
    scope: Scope
    run_id: str
    request_id: str
    graph: bool
    status: str
    history: tuple[Message, ...] = ()
    started: float = 0
    complex: bool = False
    epoch: int = 0
    thread_id: str | None = None
    remaining: float = 0


def now():
    return datetime.now(UTC).replace(tzinfo=None)


def _check_expiry(auth_expires):
    if auth_expires is not None and time() >= auth_expires:
        raise HTTPException(401, "Session expired")


def _timeouts(db, *, lock=False):
    if db.bind.dialect.name == "postgresql":
        db.execute(text("SET LOCAL statement_timeout = '2000ms'"))
    else:
        db.execute(text("PRAGMA busy_timeout=2000"))
        if lock:
            # SQLite does not implement SELECT FOR UPDATE. Lock before reading
            # the principal, sources and conversation version for a write.
            db.execute(text("BEGIN IMMEDIATE"))


def _course(db, owner_id, version, kb_id, lock=False):
    query = db.query(User).filter_by(id=owner_id, session_version=version)
    owner = (query.with_for_update() if lock else query).first()
    if not owner:
        raise HTTPException(401, "Session revoked")
    return owned_kb(kb_id, owner, db, lock=lock)


def _version(db, kb_id, lock=False):
    docs = db.query(Document.id, Document.source_version, Document.active_index, Document.generation,
                    Document.status, Document.num_chunks).filter_by(kb_id=kb_id).order_by(Document.id)
    return sha256(repr((docs.with_for_update() if lock else docs).all()).encode()).hexdigest()


def _existing(db, owner_id, version, kb_id, key, digest, auth_expires):
    run = db.query(ChatRun).filter_by(owner_id=owner_id, request_id=key).with_for_update().first()
    if run is None:
        return None
    if run.kb_id != kb_id or run.digest != digest:
        raise HTTPException(409, "Request ID already used with different content")
    if run.status == "active" and run.lease_until <= now():
        run.status = "expired"
    scope = Scope(owner_id, version, kb_id, run.conversation_id, _version(db, kb_id), auth_expires)
    return Turn(scope, run.id, key, run.graph, run.status)


def admit(owner_id: int, version: int, kb_id: int, payload: ChatRequest, *, auth_expires=None,
          model: str | None = None, shared: bool = True) -> Turn:
    """shared=False for a personal key: its quota is the user's, not the deployment's."""
    _check_expiry(auth_expires)
    started = monotonic()
    key = payload.request_id or payload.run_id or uuid4().hex
    body = payload.model_dump(exclude={"run_id", "request_id", "stream_version"})
    digest = sha256(json.dumps([kb_id, body], sort_keys=True).encode()).hexdigest()
    try:
        with SessionLocal.begin() as db:
            _timeouts(db, lock=True)
            kb = _course(db, owner_id, version, kb_id, lock=True)
            previous = _existing(db, owner_id, version, kb_id, key, digest, auth_expires)
            if previous:
                return previous
            # Pre-ledger v1 messages have no digest to verify a replay against.
            legacy = (db.query(Message.id).join(Conversation)
                      .filter(Message.run_id == key, Conversation.kb_id == kb_id).first())
            if legacy:
                raise HTTPException(409, "Request already saved")
            prior = []
            if payload.conversation_id:
                conv = db.query(Conversation).filter_by(
                    id=payload.conversation_id, kb_id=kb_id).with_for_update().first()
                if not conv:
                    raise HTTPException(404, "Conversation not found")
                db.query(ChatRun).filter_by(conversation_id=conv.id, status="active").filter(
                    ChatRun.lease_until <= now()).update({"status": "expired"})
                prior = db.query(Message).filter_by(conversation_id=conv.id).order_by(
                    Message.id.desc()).limit(8).all()[::-1]
            else:
                conv = Conversation(kb_id=kb_id, title=payload.question[:60])
                db.add(conv)
                db.flush()
            latest = prior[-1].id if prior else None
            if payload.regenerate:
                if (len(prior) < 2 or latest != payload.target_id or prior[-1].role != "assistant"
                        or prior[-2].role != "user" or prior[-2].content != payload.question):
                    raise HTTPException(409, "Conversation changed. Reload before regenerating.")
                prior = prior[:-2]
            for message in prior:
                db.expunge(message)
            scope = Scope(owner_id, version, kb_id, conv.id, _version(db, kb_id), auth_expires)
            from ..agent.facets import plan
            advanced = bool(kb.graph_enabled and kb.multi_hop and plan(payload.question))
            turn = Turn(scope, uuid4().hex, key, kb.graph_enabled, "new", tuple(prior[-6:]),
                        monotonic(), advanced)
            run = ChatRun(id=turn.run_id, owner_id=owner_id, kb_id=kb_id, conversation_id=conv.id,
                           request_id=key, digest=digest, status="active", graph=turn.graph,
                           expected_latest=latest, target_id=latest if payload.regenerate else None,
                           lease_until=now() + timedelta(seconds=turn_seconds(advanced) + _LEASE_MARGIN))
            db.add(run)
            db.flush()
            if advanced and payload.stream_version == 2:
                from ..agent.checkpoints import allocate
                from ..rag.llm import resolve_model
                thread = allocate(db, run, turn, payload.question, model or resolve_model(payload.model))
                turn = replace(turn, thread_id=thread)
            if shared:
                provider_admission(db)
            charge_in(db, owner_id)
            if monotonic() - started >= 3:
                raise HTTPException(503, "Chat admission timed out")
            return turn
    except IntegrityError:
        with SessionLocal.begin() as db:
            _timeouts(db)
            _course(db, owner_id, version, kb_id)
            previous = _existing(db, owner_id, version, kb_id, key, digest, auth_expires)
            if previous:
                return previous
        raise HTTPException(409, "Conversation busy. Reload before retrying.") from None


def _check(db, turn, lock=False):
    s = turn.scope
    _check_expiry(s.auth_expires)
    _timeouts(db, lock=lock)
    _course(db, s.owner_id, s.auth_version, s.kb_id, lock)
    query = db.query(ChatRun).filter_by(id=turn.run_id, owner_id=s.owner_id, kb_id=s.kb_id,
                                        conversation_id=s.conversation_id)
    run = (query.with_for_update() if lock else query).first()
    if not run or run.epoch != turn.epoch or run.status != "active" or run.lease_until <= now():
        raise HTTPException(409, "Run no longer active")
    if s.course_version != _version(db, s.kb_id, lock):
        raise HTTPException(409, "Sources changed")
    return run


def authorize(turn):
    with SessionLocal() as db:
        _check(db, turn)


def expire_abandoned():
    """Clear dead workers even if the client never retries their request."""
    with SessionLocal.begin() as db:
        _timeouts(db)
        db.execute(text("DELETE FROM graph_checkpoints WHERE expires <= :now"), {"now": now()})
        db.query(ChatRun).filter_by(status="active").filter(
            ChatRun.lease_until <= now()).update({"status": "expired"})


def finish(turn, status, usage=None):
    if status not in {"failed", "cancelled"}:
        raise ValueError(status)
    with SessionLocal.begin() as db:
        _timeouts(db)
        changed = db.query(ChatRun).filter_by(
            id=turn.run_id, owner_id=turn.scope.owner_id, status="active", epoch=turn.epoch
        ).update(dict(status=status, usage=json.dumps(usage)))
        if changed:
            release_check(db, turn.run_id)
            if turn.thread_id:
                from ..agent.checkpoints import remove
                remove(db, turn.run_id)
        return db.query(ChatRun.status).filter_by(id=turn.run_id).scalar()


def snapshot(user, run_id=None, *, key=None, cancel=False):
    with SessionLocal.begin() as db:
        _timeouts(db, lock=cancel)
        query = db.query(ChatRun).filter_by(owner_id=user.id)
        run = (query.filter_by(request_id=key) if key else query.filter_by(id=run_id))
        row = (run.with_for_update() if cancel else run).first()
        if not row:
            raise HTTPException(404, "Run not found")
        _course(db, user.id, user.session_version, row.kb_id)
        if cancel and row.status in {"active", "expired"}:
            row.status = "cancelled"
            release_check(db, row.id)
            if row.thread_id:
                from ..agent.checkpoints import remove
                remove(db, row.id)
        status = "expired" if row.status == "active" and row.lease_until <= now() else row.status
        recoverable = status == "expired" and bool(row.thread_id) and bool(db.scalar(text(
            "SELECT 1 FROM graph_checkpoints WHERE run_id=:r AND expires>:now"), dict(r=row.id, now=now())))
        return dict(run_id=row.id, request_id=row.request_id, conversation_id=row.conversation_id,
                    kb_id=row.kb_id, status="interrupted" if recoverable else status, resumable=recoverable)


def replay(turn):
    s = turn.scope
    _check_expiry(s.auth_expires)
    with SessionLocal() as db:
        _timeouts(db)
        _course(db, s.owner_id, s.auth_version, s.kb_id)
        run = db.query(ChatRun).filter_by(id=turn.run_id, owner_id=s.owner_id,
                                          conversation_id=s.conversation_id, kb_id=s.kb_id).first()
        if not run or run.status != "completed":
            raise HTTPException(409, "Request is " + (run.status if run else "unavailable"))
        answer = db.query(Message).filter_by(run_id=run.id, conversation_id=s.conversation_id).first()
        if not answer:
            raise HTTPException(409, "Answer was replaced. Reload the conversation.")
        saved = history_message(answer)
        validate_sources(db, s.kb_id, [(saved.citations, saved.exam_links, saved.verification)])
        return saved, run.route


def publish(turn, question, content, cites, links, verification, route, usage, cancelled=None):
    deadline = min(turn.started + (turn.remaining or turn_seconds(turn.complex)), monotonic() + 3)
    s = turn.scope
    _check_expiry(s.auth_expires)
    for attempt in range(2):
        try:
            with SessionLocal.begin() as db:
                run = _check(db, turn, lock=True)
                conv = db.query(Conversation).filter_by(id=s.conversation_id, kb_id=s.kb_id).with_for_update().first()
                old = db.query(Message).filter_by(conversation_id=s.conversation_id).order_by(Message.id.desc()).first()
                if not conv or (old.id if old else None) != run.expected_latest:
                    raise HTTPException(409, "Conversation changed")
                validate_sources(db, s.kb_id, [(cites, links, verification)])
                if any(not c["available"] for c in cites + links):
                    raise HTTPException(409, "Evidence changed")
                if not run.target_id:
                    db.add(Message(conversation_id=conv.id, role="user", content=question))
                answer = Message(conversation_id=conv.id, role="assistant", run_id=run.id,
                                 content=content, citations=json.dumps(cites),
                                 evidence=json.dumps({"version": 1, "exam_links": links}),
                                 verification=json.dumps(verification) if verification else None)
                db.add(answer)
                db.flush()
                if run.target_id:
                    db.delete(old)
                # Conditional write also fences SQLite where FOR UPDATE is ignored.
                updated = db.query(ChatRun).filter_by(id=run.id, status="active").filter(
                    ChatRun.lease_until > now()).update(dict(status="completed", route=route,
                                                             usage=json.dumps(usage)))
                if updated != 1:
                    raise HTTPException(409, "Lost publication lease")
                if turn.thread_id:
                    from ..agent.checkpoints import remove
                    remove(db, turn.run_id)
                release_check(db, turn.run_id)
                _check_expiry(s.auth_expires)
                if cancelled is not None and cancelled.is_set():
                    raise HTTPException(409, "Cancelled before publication")
                if monotonic() >= deadline:
                    raise HTTPException(503, "Publication timed out")
                return answer.id
        except OperationalError:
            # The server might have committed before losing the acknowledgement.
            with SessionLocal() as db:
                saved = db.query(Message.id).filter_by(run_id=turn.run_id,
                                                       conversation_id=s.conversation_id).scalar()
                if saved:
                    return replay(turn)[0].id
            if attempt or monotonic() >= deadline:
                raise
