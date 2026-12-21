"""Versioned SSE transport and owner-scoped conversation endpoints."""
import asyncio
from contextlib import suppress
import json
import logging

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..agent.budgets import Budget, Exhausted
from ..agent.graph import execute
from ..agent.nodes import Context
from ..auth import get_current_user, owned_kb
from ..database import get_db
from ..models import User, KnowledgeBase, Conversation, Message
from ..rag.generator import NOT_FOUND_ANSWER
from ..rag.llm import resolve_model, ProviderError
from ..ratelimit import limiter
from ..schemas import ChatRequest, ConversationOut, ConversationDetail, ConversationUpdate
from ..services import chat_runs, provider_keys
from ..services.evidence import history_message, validate_sources

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/chat", tags=["chat"])


def _owned_conversation_or_404(conv_id: int, user: User, db: Session) -> Conversation:
    conv = (db.query(Conversation)
            .join(KnowledgeBase, Conversation.kb_id == KnowledgeBase.id)
            .filter(Conversation.id == conv_id, KnowledgeBase.owner_id == user.id)
            .first())
    if not conv:
        raise HTTPException(404, "Conversation not found")
    return conv


def _event(kind, **fields):
    return "data: " + json.dumps(dict(type=kind, **fields)) + "\n\n"


TRUNCATED_NOTE = "\n\n*This answer hit its length limit. Ask for the rest to continue.*"


def _done(turn, public_id, message_id, route, citations, links, verification, answer, replaced):
    return _event("done", message_id=message_id, run_id=public_id,
                  conversation_id=turn.scope.conversation_id, citations=citations,
                  exam_links=links, verification=verification, route=route,
                  **({"content": answer} if replaced else {}))


class Writer:
    def __init__(self, turn):
        self.turn = turn
        self.seq = turn.epoch * 100000

    def send(self, kind, **fields):
        self.seq += 1
        return _event(kind, v=2, request_id=self.turn.request_id, run_id=self.turn.run_id,
                      seq=self.seq, **fields)


def _response(stream):
    return StreamingResponse(stream, media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


async def _stream(request, turn, public_id, question, model, v2=False, recovery=None, llm=None):
    budget = Budget(turn.complex, started=turn.started, run_id=turn.run_id, guard=lambda: chat_runs.authorize(turn))
    loop = asyncio.get_running_loop()
    tokens = asyncio.Queue()
    context = Context(turn, question, model, budget,
                      lambda token: loop.call_soon_threadsafe(tokens.put_nowait, token), llm=llm)
    if turn.remaining:
        budget.deadline = turn.started + turn.remaining
    if turn.thread_id:
        from ..agent.checkpoints import Saver
        try:
            context.saver = await asyncio.to_thread(Saver, context, recovery)
        except Exception:
            yield Writer(turn).send("error", code="recovery_unavailable", retryable=False)
            return
    writer = Writer(turn)
    if v2:
        context.event = lambda kind, **data: loop.call_soon_threadsafe(tokens.put_nowait, (kind, data))
    heartbeat = loop.time() + 15
    task = asyncio.create_task(execute(context))
    task.add_done_callback(lambda _: tokens.put_nowait(None))
    status = "cancelled"
    try:
        if v2:
            yield writer.send("run_started", conversation_id=turn.scope.conversation_id)
        while True:
            try:
                token = await asyncio.wait_for(tokens.get(), min(.25, budget.remaining()))
            except TimeoutError:
                if await request.is_disconnected():
                    return
                if loop.time() >= heartbeat:
                    heartbeat = loop.time() + 15
                    yield ": heartbeat\n\n"
                if v2:
                    await asyncio.to_thread(chat_runs.authorize, turn)
                continue
            if await request.is_disconnected():
                return
            if token is None:
                break
            if isinstance(token, tuple):
                yield writer.send(token[0], **token[1])
            elif v2:
                yield writer.send("token", content=token, provisional=True)
            else:
                yield _event("token", content=token)
        state = await task
        if context.truncated and context.answer != NOT_FOUND_ANSWER:
            context.answer += TRUNCATED_NOTE
            context.edited = True
        budget.take("nodes")
        with budget.stage("commit") as seconds:
            async with asyncio.timeout(seconds):
                message_id = await asyncio.to_thread(
                    chat_runs.publish, turn, question, context.answer, context.citations,
                    context.links, context.verification, state["route"], dict(budget.used), budget.cancelled)
        status = "completed"
        if v2:
            yield writer.send("done", conversation_id=turn.scope.conversation_id, message_id=message_id,
                              route=state["route"], citations=context.citations, exam_links=context.links,
                              verification=context.verification, content=context.answer)
            return
        yield _done(turn, public_id, message_id, state["route"], context.citations,
                    context.links, context.verification, context.answer,
                    context.replaced or context.edited)
    except Exception as exc:
        budget.cancelled.set()
        status = "failed"
        logger.warning("Chat stopped run=%s reason=%s", turn.run_id, type(exc).__name__)
        message = "Answer interrupted. Reload the conversation and try again."
        if isinstance(exc, ProviderError):
            message = str(exc)
        if isinstance(exc, (Exhausted, TimeoutError)):
            message = "Chat limit reached. Try a shorter question."
        if v2:
            stopped = None
            with suppress(Exception):
                stopped = await asyncio.to_thread(chat_runs.finish, turn, status, dict(budget.used))
            if stopped == "completed":
                saved, route = await asyncio.to_thread(chat_runs.replay, turn)
                yield writer.send("done", conversation_id=turn.scope.conversation_id, message_id=saved.id,
                                  route=route, content=saved.content, citations=saved.citations,
                                  exam_links=saved.exam_links, verification=saved.verification)
            elif stopped == "cancelled":
                yield writer.send("cancelled", conversation_id=turn.scope.conversation_id)
            else:
                limited = getattr(exc, "status", getattr(exc, "status_code", None)) == 429
                rejected = isinstance(exc, ProviderError) and exc.status == 403
                detail = getattr(exc, "detail", None)
                code = "provider_limited" if limited else "key_rejected" if rejected else "interrupted"
                yield writer.send("error", code=code, retryable=not rejected,
                                  **({"retry_after_s": 60} if limited else {}),
                                  **({"detail": detail} if (limited or rejected) and isinstance(detail, str) else {}))
        else:
            yield _event("error", error=message)
    finally:
        budget.cancelled.set()
        task.cancel()
        with anyio.CancelScope(shield=True):
            with suppress(asyncio.CancelledError, Exception):
                await task
            if status != "completed":
                try:
                    if status == "cancelled" and context.saver:
                        await asyncio.to_thread(context.saver.debit, 0, True)
                    else:
                        await asyncio.to_thread(chat_runs.finish, turn, status, dict(budget.used))
                except Exception:
                    logger.warning("Run cleanup deferred to lease expiry run=%s", turn.run_id)


@router.post("/{kb_id}")
@limiter.limit("30/minute")
def chat_endpoint(request: Request, kb_id: int, payload: ChatRequest, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    v2 = payload.stream_version == 2
    if v2 and not payload.request_id:
        raise HTTPException(422, "Version 2 requires request_id")
    owner_id, version = user.id, user.session_version
    db.close()
    # A personal key brings its own models and quota. The free tier keeps the picker's model.
    profile = provider_keys.load(owner_id)
    model = profile.strong if profile else resolve_model(payload.model, "stream")
    turn = chat_runs.admit(owner_id, version, kb_id, payload, auth_expires=request.state.auth_expires,
                           model=model, shared=profile is None)
    public_id = payload.run_id or turn.request_id
    if turn.status == "new":
        stream = _stream(request, turn, public_id, payload.question, model, v2, llm=profile)
    else:
        saved, route = chat_runs.replay(turn)
        if v2:
            writer = Writer(turn)
            return _response(iter([writer.send("run_started", conversation_id=turn.scope.conversation_id),
                                   writer.send("done", message_id=saved.id, route=route, content=saved.content,
                                               conversation_id=turn.scope.conversation_id, citations=saved.citations,
                                               exam_links=saved.exam_links, verification=saved.verification)]))
        stream = iter([_event("token", content=saved.content),
                       _done(turn, public_id, saved.id, route, saved.citations, saved.exam_links,
                             saved.verification, saved.content, bool((saved.verification or {}).get("revised")))])
    return _response(stream)


@router.get("/runs/{run_id}")
def status(run_id: str, user: User = Depends(get_current_user)):
    return chat_runs.snapshot(user, run_id)


@router.get("/requests/{key}")
def by_request(key: str, user: User = Depends(get_current_user)):
    return chat_runs.snapshot(user, key=key)


@router.post("/runs/{run_id}/cancel")
def cancel(run_id: str, user: User = Depends(get_current_user)):
    return chat_runs.snapshot(user, run_id, cancel=True)


@router.post("/runs/{run_id}/resume")
@limiter.limit("10/minute")
def resume(request: Request, run_id: str, user: User = Depends(get_current_user)):
    from ..agent.checkpoints import resume as recover
    turn, data = recover(user.id, user.session_version, run_id, request.state.auth_expires)
    profile = provider_keys.load(user.id)
    model = data["model"]
    if profile is None:
        try:
            model = resolve_model(model, "stream")
        except ProviderError:
            model = resolve_model(None, "stream")  # started on a personal key since removed
    return _response(_stream(request, turn, run_id, data["question"], model, True, data, llm=profile))


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(kb_id: int, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    owned_kb(kb_id, user, db)
    return (db.query(Conversation)
            .filter(Conversation.kb_id == kb_id, Conversation.messages.any())
            .order_by(Conversation.created_at.desc())
            .all())


@router.get("/conversations/{conv_id}", response_model=ConversationDetail)
def get_conversation(conv_id: int, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    conv = _owned_conversation_or_404(conv_id, user, db)
    msgs = (db.query(Message)
            .filter_by(conversation_id=conv.id)
            .order_by(Message.created_at.asc(), Message.id.asc())
            .all())
    messages = [history_message(m) for m in msgs]
    validate_sources(db, conv.kb_id, [(m.citations, m.exam_links, m.verification) for m in messages])
    return ConversationDetail(
        id=conv.id, title=conv.title, created_at=conv.created_at,
        messages=messages,
    )


@router.patch("/conversations/{conv_id}", response_model=ConversationOut)
def rename_conversation(conv_id: int, payload: ConversationUpdate,
                        db: Session = Depends(get_db),
                        user: User = Depends(get_current_user)):
    conv = _owned_conversation_or_404(conv_id, user, db)
    title = payload.title.strip()
    if not title:
        raise HTTPException(400, "title cannot be empty")
    conv.title = title[:60]
    db.commit()
    db.refresh(conv)
    return conv


@router.delete("/conversations/{conv_id}")
def delete_conversation(conv_id: int, db: Session = Depends(get_db),
                        user: User = Depends(get_current_user)):
    conv = _owned_conversation_or_404(conv_id, user, db)
    db.delete(conv)
    db.commit()
    return {"deleted": conv_id}
