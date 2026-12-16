"""SSE v1 transport and owner-scoped conversation endpoints."""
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
from ..rag.llm import resolve_model, ProviderError
from ..ratelimit import limiter
from ..schemas import ChatRequest, ConversationOut, ConversationDetail, ConversationUpdate
from ..services import chat_runs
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


def _done(turn, public_id, message_id, route, citations, links, verification, answer, replaced):
    return _event("done", message_id=message_id, run_id=public_id,
                  conversation_id=turn.scope.conversation_id, citations=citations,
                  exam_links=links, verification=verification, route=route,
                  **({"content": answer} if replaced else {}))


async def _stream(request, turn, public_id, question, model):
    budget = Budget(started=turn.started, run_id=turn.run_id, guard=lambda: chat_runs.authorize(turn))
    loop = asyncio.get_running_loop()
    tokens = asyncio.Queue()
    context = Context(turn, question, model, budget,
                      lambda token: loop.call_soon_threadsafe(tokens.put_nowait, token))
    task = asyncio.create_task(execute(context))
    task.add_done_callback(lambda _: tokens.put_nowait(None))
    status = "cancelled"
    try:
        while True:
            try:
                token = await asyncio.wait_for(tokens.get(), min(.25, budget.remaining()))
            except TimeoutError:
                if await request.is_disconnected():
                    return
                continue
            if await request.is_disconnected():
                return
            if token is None:
                break
            yield _event("token", content=token)
        state = await task
        budget.take("nodes")
        with budget.stage("commit") as seconds:
            async with asyncio.timeout(seconds):
                message_id = await asyncio.to_thread(
                    chat_runs.publish, turn, question, context.answer, context.citations,
                    context.links, context.verification, state["route"], dict(budget.used), budget.cancelled)
        status = "completed"
        yield _done(turn, public_id, message_id, state["route"], context.citations,
                    context.links, context.verification, context.answer, context.replaced)
    except Exception as exc:
        budget.cancelled.set()
        status = "failed"
        logger.warning("Chat stopped run=%s reason=%s", turn.run_id, type(exc).__name__)
        message = "Answer interrupted. Reload the conversation and try again."
        if isinstance(exc, ProviderError):
            message = str(exc)
        if isinstance(exc, (Exhausted, TimeoutError)):
            message = "Chat limit reached. Try a shorter question."
        yield _event("error", error=message)
    finally:
        budget.cancelled.set()
        task.cancel()
        with anyio.CancelScope(shield=True):
            with suppress(asyncio.CancelledError, Exception):
                await task
            if status != "completed":
                try:
                    await asyncio.to_thread(chat_runs.finish, turn, status, dict(budget.used))
                except Exception:
                    logger.warning("Run cleanup deferred to lease expiry run=%s", turn.run_id)


@router.post("/{kb_id}")
@limiter.limit("30/minute")
def chat_endpoint(request: Request, kb_id: int, payload: ChatRequest, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    owner_id, version = user.id, user.session_version
    db.close()
    model = resolve_model(payload.model, "stream")
    turn = chat_runs.admit(owner_id, version, kb_id, payload, auth_expires=request.state.auth_expires)
    public_id = payload.run_id or turn.request_id
    if turn.status == "new":
        stream = _stream(request, turn, public_id, payload.question, model)
    else:
        saved, route = chat_runs.replay(turn)
        stream = iter([_event("token", content=saved.content),
                       _done(turn, public_id, saved.id, route, saved.citations, saved.exam_links,
                             saved.verification, saved.content, bool((saved.verification or {}).get("revised")))])
    return StreamingResponse(stream, media_type="text/event-stream")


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
