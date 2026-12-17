"""Closed arguments and source checks. Tool callers never choose their scope."""
from threading import BoundedSemaphore
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import tuple_

from ..config import settings
from ..database import SessionLocal
from ..models import Chunk, Document
from ..rag import retriever
from ..services.chat_runs import Turn, authorize
from .budgets import Budget, Exhausted, current_stage

# Keep the slot until native inference actually returns, even after a caller timeout.
_cpu = BoundedSemaphore(1)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, str_strip_whitespace=True)


class Task(Strict):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,32}$")
    operation: Literal["retrieve_evidence", "search_notes", "search_exam_papers"] = "retrieve_evidence"
    query: str = Field(default="", max_length=512)
    depends_on: list[str] = Field(default_factory=list, max_length=2)


class Plan(Strict):
    """Validate ordered dependencies only. Only server-authored operations are permitted."""
    tasks: list[Task] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def ordered(self):
        depths = {}
        for task in self.tasks:
            if (len(set(task.depends_on)) != len(task.depends_on) or task.id in depths
                    or any(parent not in depths for parent in task.depends_on)):
                raise ValueError("Duplicate or out-of-order task")
            depths[task.id] = 1 + max((depths[p] for p in task.depends_on), default=0)
            if depths[task.id] > 2:
                raise ValueError("Too many levels")
        return self


class Search(Strict):
    query: str = Field(min_length=1, max_length=512)
    k: int = Field(default=5, ge=1, le=5)


class Ref(Strict):
    doc_id: int
    source_version: str
    index_version: int
    chunk_index: int
    page: int
    source_file: str
    doc_type: Literal["notes", "exam"]

    def key(self):
        return self.doc_id, self.source_version, self.index_version, self.chunk_index, self.page


def search(turn: Turn, budget: Budget, task: Task, args: Search):
    return scoped_search(turn.scope.kb_id, lambda: authorize(turn), budget, task, args)


def scoped_search(kb, guard, budget: Budget, task: Task, args: Search):
    """Do one retrieval only. Verify active SQL rows before exposing any text."""
    budget.take("tools")
    budget.take("searches")
    if budget.persist:
        budget.persist()
    kind = {"retrieve_evidence": None, "search_notes": "notes", "search_exam_papers": "exam"}[task.operation]
    n = min(max(1, settings.retrieve_candidates), budget.limits["candidates"])
    stage = current_stage.get()
    if not stage or not _cpu.acquire(timeout=stage.remaining()):
        raise Exhausted("CPU capacity")
    try:
        guard()
        stage.remaining()
        hits = retriever.retrieve(kb, args.query, top_n=n, top_k=args.k, use_reranker=True, doc_type=kind)
        stage.remaining()
    finally:
        _cpu.release()
    if len(hits) > args.k:
        raise ValueError("Too many results")
    refs = [Ref.model_validate(h["metadata"]) for h in hits]
    if not refs:
        return [], []
    keys = {(r.doc_id, r.index_version, r.chunk_index) for r in refs}
    with SessionLocal() as db:
        rows = (db.query(Chunk, Document.source_version).join(Document, Chunk.doc_id == Document.id)
                .filter(Chunk.kb_id == kb, Document.kb_id == kb, Document.active_index == Chunk.index_version,
                        tuple_(Chunk.doc_id, Chunk.index_version, Chunk.chunk_index).in_(keys)))
        known = {((c.doc_id, version, c.index_version, c.chunk_index, c.page),
                  c.doc_type, c.source_file): c.text for c, version in rows}
    if len(keys) != len(refs):
        raise ValueError("Duplicate evidence")
    for ref, hit in zip(refs, hits, strict=True):
        if ((kind and ref.doc_type != kind) or not hit["text"]
                or known.get((ref.key(), ref.doc_type, ref.source_file)) != hit["text"]):
            raise ValueError("Unexpected evidence")
    return hits, [r.key() for r in refs]
