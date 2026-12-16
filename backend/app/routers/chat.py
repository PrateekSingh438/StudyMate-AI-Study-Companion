"""Streaming chat. Retrieve -> build prompt -> stream tokens -> persist -> send
final metadata (citations + exam links). DB writes happen in a fresh session
inside the generator because the request-scoped session closes when streaming
starts. Exam links are computed inside the stream, after the tokens, so they
never delay the first token.

Also exposes conversation history endpoints (list / detail / rename / delete),
each scoped to the authenticated user's knowledge bases."""
import json
import logging
import re
from uuid import uuid4
from anyio import from_thread
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from ..database import get_db, SessionLocal
from ..ratelimit import limiter, charge
from ..auth import get_current_user, owned_kb
from ..models import User, KnowledgeBase, Conversation, Message
from ..schemas import ChatRequest, ConversationOut, ConversationDetail, ConversationUpdate, MessageOut
from ..config import settings
from ..rag.retriever import retrieve_with_retry
from ..rag.query_router import route, CONVERSATIONAL_SYSTEM
from ..rag.generator import build_messages, citations_from_hits, NOT_FOUND_ANSWER
from ..rag.llm import chat, chat_stream, resolve_model, ProviderError
from ..rag.exam_linker import find_related_exam_questions
from ..rag.verifier import self_check, revise_answer

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])

# Inline citation tags ([S1], [S2]...) only mean something next to the sources of
# the SAME turn. Strip them from history so the model doesn't imitate tags that
# point at sources the current answer doesn't have.
_TAG_RE = re.compile(r"\s*\[S\d+\]")
# Words that signal the question leans on conversation context.
_REFERENTIAL = re.compile(
    r"\b(that|this|it|these|those|above|previous|same)\b", re.I)

_REWRITE_SYSTEM = (
    "Rewrite the student's follow-up message as ONE standalone search query about "
    "their study material, resolving references like 'that' or 'it' from the "
    "conversation. Keep it short. Output ONLY the rewritten query."
)


def _owned_conversation_or_404(conv_id: int, user: User, db: Session) -> Conversation:
    conv = (db.query(Conversation)
            .join(KnowledgeBase, Conversation.kb_id == KnowledgeBase.id)
            .filter(Conversation.id == conv_id, KnowledgeBase.owner_id == user.id)
            .first())
    if not conv:
        raise HTTPException(404, "Conversation not found")
    return conv


def _retrieval_query(question: str, prior: list) -> str:
    """A follow-up like "explain that again" retrieves garbage on its own. When the
    question looks context-dependent, ask the (fast, default) LLM to rewrite it as
    a standalone query; fall back to prepending the previous question if that
    fails. Standalone questions pass through untouched."""
    if not prior:
        return question
    if not _REFERENTIAL.search(question) and question.lower().strip(" .!?") not in {"more", "elaborate", "explain again"}:
        return question
    last_user = next((m.content for m in reversed(prior) if m.role == "user"), None)
    if not last_user:
        return question
    convo = "\n".join(f"{m.role}: {m.content[:300]}" for m in prior[-4:])
    try:
        rewritten = chat(
            [{"role": "system", "content": _REWRITE_SYSTEM},
             {"role": "user", "content": f"Conversation:\n{convo}\n\nFollow-up: {question}"}],
            temperature=0.0, max_tokens=60).strip().strip('"')
        if rewritten:
            return rewritten
    except Exception:
        logger.warning("Follow-up query rewrite failed; using heuristic")
    return f"{last_user} {question}"


def _mark_used_citations(citations: list, answer: str) -> list:
    """Flag which retrieved sources the answer actually cited, so the UI can show
    real citations prominently and the merely-retrieved ones dimmed."""
    used = set(re.findall(r"\[S(\d+)\]", answer))
    for c in citations:
        c["used"] = c["tag"].lstrip("S") in used
    return citations


def checked_answer(question, hits, draft, model):
    def check(answer):
        try:
            result = self_check(answer, hits)
        except Exception:
            return {"verdict": "unavailable", "unsupported": [], "revised": False}
        tags = re.findall(r"\[S(\d+)\]", answer)
        valid = {str(i + 1) for i in range(len(hits))}
        if result["verdict"] == "pass" and (not tags or any(tag not in valid for tag in tags)):
            result["verdict"] = "unavailable"
        return result

    result = check(draft)
    if result["verdict"] == "fail" and result["unsupported"]:
        try:
            new = revise_answer(question, hits, draft, result["unsupported"], model=model)
        except Exception:
            return draft, result
        if new and new != draft:
            return new, {**check(new), "revised": True, "rechecked": True}
    return draft, result


@router.post("/{kb_id}")
@limiter.limit("30/minute")
def chat_endpoint(request: Request, kb_id: int, payload: ChatRequest, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    owned_kb(kb_id, user, db)
    question = payload.question
    conversation_id = payload.conversation_id
    model = resolve_model(payload.model, "stream")
    regenerate = payload.regenerate
    run_id = payload.run_id or uuid4().hex
    owner_id, version = user.id, user.session_version
    prior = []
    if conversation_id:
        if not db.query(Conversation).filter_by(id=conversation_id, kb_id=kb_id).first():
            raise HTTPException(404, "Conversation not found")
        prior = db.query(Message).filter_by(conversation_id=conversation_id).order_by(
            Message.id.desc()).limit(8).all()[::-1]
    latest = prior[-1].id if prior else None
    if regenerate:
        if (len(prior) < 2 or latest != payload.target_id or prior[-1].role != "assistant"
                or prior[-2].role != "user" or prior[-2].content != question):
            raise HTTPException(409, "This conversation changed. Reload before regenerating.")
        prior = prior[:-2]
    if db.query(Message.id).filter_by(run_id=run_id).first():
        raise HTTPException(409, "Request already saved")
    db.close()
    charge(owner_id)
    history = [{"role": m.role, "content": _TAG_RE.sub("", m.content)}
               for m in prior[-6:]]

    # Adaptive routing: pure small talk / meta-conversation turns skip the whole
    # retrieval stack and answer from history with a light prompt. Everything
    # else takes the full grounded pipeline.
    query_route = route(question)
    if query_route == "conversational":
        hits, citations, retrieval_query = [], [], question
        messages = ([{"role": "system", "content": CONVERSATIONAL_SYSTEM}]
                    + history + [{"role": "user", "content": question}])
    else:
        retrieval_query = _retrieval_query(question, prior)
        # Bounded agentic retry: if the relevance floor empties the pool, the
        # query is reformulated once and searched again before we give up.
        hits, retry_info = retrieve_with_retry(kb_id, retrieval_query, use_reranker=True)
        retrieval_query = retry_info["final_query"]
        citations = citations_from_hits(hits)
        messages = build_messages(question, hits, history=history)

    def persist(full, cites, verification, exam_links):
        with SessionLocal.begin() as s:
            owner = s.query(User).filter_by(id=owner_id, session_version=version).first()
            if not owner:
                raise HTTPException(401, "Session revoked")
            owned_kb(kb_id, owner, s, lock=True)
            if conversation_id:
                conv = s.query(Conversation).filter_by(id=conversation_id, kb_id=kb_id).with_for_update().first()
                old = s.query(Message).filter_by(conversation_id=conversation_id).order_by(Message.id.desc()).first()
                if not conv or (old.id if old else None) != latest:
                    raise HTTPException(409, "Conversation changed")
            else:
                conv = Conversation(kb_id=kb_id, title=question[:60])
                s.add(conv)
                s.flush()
            if not regenerate:
                s.add(Message(conversation_id=conv.id, role="user", content=question))
            validate_sources(s, kb_id, [(cites, exam_links, verification)])
            answer = Message(conversation_id=conv.id, role="assistant", run_id=run_id,
                             content=full, citations=json.dumps(cites),
                             evidence=json.dumps({"version": 1, "exam_links": exam_links}),
                             verification=json.dumps(verification) if verification else None)
            s.add(answer)
            s.flush()
            if regenerate:
                # Flush first so SQLite cannot reuse the target id.
                s.delete(old)
            return conv.id, answer.id

    def failure(message):
        return "data: " + json.dumps({"type": "error", "error": message}) + "\n\n"

    def stream():
        full = ""
        if query_route == "retrieval" and not hits:
            # Nothing relevant in the KB (even after the retry) — answer
            # honestly without an LLM call.
            full = NOT_FOUND_ANSWER
            yield f"data: {json.dumps({'type': 'token', 'content': full})}\n\n"
        else:
            try:
                for tok in chat_stream(messages, model=model):
                    if from_thread.run(request.is_disconnected):
                        return
                    full += tok
                    yield f"data: {json.dumps({'type': 'token', 'content': tok})}\n\n"
            except Exception as exc:
                logger.warning("Generation interrupted")
                yield failure(str(exc) if isinstance(exc, ProviderError) else "Answer interrupted. Please retry.")
                return
        if not full.strip():
            yield failure("Empty answer. Please retry.")
            return

        verification = None
        if settings.self_check and hits and full.strip() != NOT_FOUND_ANSWER:
            full, verification = checked_answer(question, hits, full, model)

        cites = _mark_used_citations(citations, full)
        # Related past-exam questions are nice-to-have metadata: computed after the
        # tokens so they never delay the answer, and never allowed to break it.
        exam_links = []
        if hits:
            try:
                exam_links = find_related_exam_questions(kb_id, retrieval_query)
            except Exception:
                logger.warning("Exam-link lookup failed")
        if from_thread.run(request.is_disconnected):
            return
        try:
            cid, answer_id = persist(full, cites, verification, exam_links)
        except Exception:
            logger.warning("Chat commit declined")
            yield failure("Answer could not be saved. Reload the conversation and try again.")
            return
        done = {"type": "done", "message_id": answer_id, "run_id": run_id, "conversation_id": cid, "citations": cites,
                "exam_links": exam_links, "verification": verification,
                "route": query_route}
        if verification and verification.get("revised"):
            # The revised text replaces the streamed draft on the client.
            done["content"] = full
        yield "data: " + json.dumps(done) + "\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(kb_id: int, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    owned_kb(kb_id, user, db)
    return (db.query(Conversation)
            .filter_by(kb_id=kb_id)
            .order_by(Conversation.created_at.desc())
            .all())


def validate_sources(db, kb_id, messages):
    """Check all references for a history page in batches, including old indexes."""
    from ..models import Chunk, Document
    from sqlalchemy import tuple_

    def key(item):
        return (item.get("doc_id"), item.get("index_version"), item.get("chunk_index"))

    keys = list({key(item) for cites, links, _ in messages for item in cites + links
                 if item.get("source_version") and all(type(i) is int for i in key(item))})
    known = {}
    for start in range(0, len(keys), 250):
        rows = (db.query(Chunk.doc_id, Chunk.index_version, Chunk.chunk_index, Document.source_version,
                         Chunk.page, Chunk.source_file)
                .join(Document, Document.id == Chunk.doc_id)
                .filter(Document.kb_id == kb_id, Chunk.kb_id == kb_id,
                        tuple_(Chunk.doc_id, Chunk.index_version, Chunk.chunk_index)
                        .in_(keys[start:start + 250])))
        known.update((row[:3], row[3:]) for row in rows)
    for cites, links, verification in messages:
        for item in cites + links:
            item["available"] = bool(item.get("source_version") and item.get("page")
                                     and known.get(key(item)) == (item["source_version"],
                                                                  item["page"], item.get("source_file")))
        if verification and verification.get("verdict") == "pass":
            if (not any(c.get("used") for c in cites)
                    or any(not c["available"] for c in cites if c.get("used", True))
                    or (verification.get("revised") and not verification.get("rechecked"))):
                verification["verdict"] = "unavailable"


def history_message(message):
    evidence = json.loads(message.evidence or "{}")
    links = evidence.get("exam_links", []) if evidence.get("version") == 1 else []
    return MessageOut(id=message.id, role=message.role, content=message.content,
                      citations=json.loads(message.citations or "[]"), exam_links=links,
                      verification=json.loads(message.verification or "null"),
                      created_at=message.created_at)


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
