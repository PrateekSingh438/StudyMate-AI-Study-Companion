"""One encrypted, replace-only checkpoint per LangGraph thread.

Persist at the conditional edge, before dispatching the next node. No pickles,
message history, runtime objects, tokens or document text in graph state.
"""
from base64 import urlsafe_b64encode
from dataclasses import replace
from datetime import datetime, timedelta
from functools import lru_cache
from hashlib import sha256
import json
from time import monotonic
from uuid import uuid4

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from ..config import settings
from ..database import SessionLocal
from ..models import ChatRun, Chunk, Conversation, Message
from ..rag import store
from ..rag.generator import citations_from_hits
from ..services import chat_runs as runs
from . import facets
from .tools import Ref

WINDOW = timedelta(minutes=15)
SLOT = 65536


@lru_cache(maxsize=1)
def pool(url):
    return ConnectionPool(url, min_size=0, max_size=2, timeout=2,
                          kwargs=dict(autocommit=True, row_factory=dict_row, connect_timeout=2))


def cipher():
    return Fernet(urlsafe_b64encode(sha256(("graph-v1:" + settings.secret_key).encode()).digest()))


def seal(data):
    blob = cipher().encrypt(json.dumps(data, separators=(",", ":")).encode())
    if len(blob) > SLOT:
        raise ValueError("Checkpoint overflow")
    return blob


def allocate(db, run, turn, question, model):
    if not settings.checkpoint_url or db.bind.dialect.name != "postgresql":
        return None
    db.execute(text("SELECT pg_advisory_xact_lock(8371204)"))
    # Reserve a full slot for every thread, with space for table and index overhead.
    if db.scalar(text("SELECT count(*) FROM graph_checkpoints")) >= 680 or db.scalar(
            text("SELECT pg_total_relation_size('graph_checkpoints')")) >= 45000000:
        return None
    thread = run.thread_id = uuid4().hex
    data = dict(version=1, thread=thread, run=run.id, owner=run.owner_id, kb=run.kb_id,
                auth=turn.scope.auth_version, course=turn.scope.course_version,
                question=question, model=model, next="route", receipts={}, usage={},
                remaining=75, lease=12, epoch=0,
                absolute=(runs.now() + WINDOW + timedelta(seconds=75)).isoformat())
    run.lease_until = runs.now() + timedelta(seconds=12)
    db.execute(text("INSERT INTO graph_checkpoints VALUES (:t,:r,:data,:expires)"),
               dict(t=thread, r=run.id, data=seal(data), expires=run.lease_until + WINDOW))
    return thread


def remove(db, run_id):
    db.execute(text("DELETE FROM graph_checkpoints WHERE run_id=:r"), {"r": run_id})


def load(db, turn):
    blob = db.scalar(text("SELECT payload FROM graph_checkpoints WHERE run_id=:r AND thread_id=:t "
                          "AND expires>:now"), dict(r=turn.run_id, t=turn.thread_id, now=runs.now()))
    if blob:
        try:
            data = json.loads(cipher().decrypt(bytes(blob)))
            s = turn.scope
            if (data["version"], data["thread"], data["run"], data["owner"], data["kb"], data["auth"],
                data["course"], data["epoch"]) == (1, turn.thread_id, turn.run_id, s.owner_id, s.kb_id,
                                                   s.auth_version, s.course_version, turn.epoch):
                return data
        except (InvalidToken, ValueError, KeyError):
            pass
    raise HTTPException(409, "Recovery unavailable")


def resume(owner, version, run_id, expires):
    runs._check_expiry(expires)
    try:
        with SessionLocal.begin() as db:
            runs._timeouts(db, lock=True)
            row = db.query(ChatRun).filter_by(id=run_id, owner_id=owner).first()
            if not row:
                raise HTTPException(404, "Run not found")
            runs._course(db, owner, version, row.kb_id, True)
            db.refresh(row, with_for_update=True)
            if (not settings.checkpoint_url or not row.thread_id or
                    not (row.status == "expired" or row.status == "active" and row.lease_until <= runs.now())):
                raise HTTPException(409, "Run cannot resume")
            db.query(Conversation).filter_by(id=row.conversation_id, kb_id=row.kb_id).with_for_update().one()
            prior = db.query(Message).filter_by(conversation_id=row.conversation_id).order_by(
                Message.id.desc()).limit(8).all()[::-1]
            if (prior[-1].id if prior else None) != row.expected_latest:
                raise HTTPException(409, "Conversation changed")
            if row.target_id:
                prior = prior[:-2]
            for msg in prior:
                db.expunge(msg)
            scope = runs.Scope(owner, version, row.kb_id, row.conversation_id,
                               runs._version(db, row.kb_id, True), expires)
            turn = runs.Turn(scope, row.id, row.request_id, True, "new", tuple(prior[-6:]),
                             monotonic(), True, row.epoch, row.thread_id)
            data = load(db, turn)
            # A dead worker may have spent its entire outstanding lease.
            if runs.now() >= datetime.fromisoformat(data["absolute"]):
                raise HTTPException(409, "Recovery window closed")
            if data["receipts"] and list(data["receipts"].values())[-1] != data["next"]:
                raise HTTPException(409, "Inconsistent operation receipt")
            remaining = data["remaining"] - data["lease"]
            if remaining <= 3:
                raise HTTPException(409, "Compute budget exhausted")
            row.epoch += 1
            row.status = "active"
            lease = min(remaining, 12)
            row.lease_until = runs.now() + timedelta(seconds=lease)
            data.update(epoch=row.epoch, remaining=remaining, lease=lease)
            db.execute(text("UPDATE graph_checkpoints SET payload=:p WHERE run_id=:r"),
                       dict(p=seal(data), r=row.id))
            return replace(turn, epoch=row.epoch, remaining=remaining), data
    except IntegrityError:
        raise HTTPException(409, "Conversation busy") from None


def reference(hit):
    return [Ref.model_validate(hit["metadata"]).key(), len(hit["text"]),
            sha256(hit["text"].encode()).hexdigest(), hit.get("ranks", {})]


class Saver:
    def __init__(self, context, recovery):
        self.c = context
        t = context.turn
        with SessionLocal() as db:
            runs._check(db, t)
            self.data = d = recovery or load(db, t)
            context.budget.used.update(d["usage"])
            context.budget.persist = self.debit
            if d["next"] not in {"route", "plan"}:
                context.plan = facets.plan(context.question)
            def restore(ref):
                key, length, digest, ranks = ref
                row, version = db.execute(store._active(t.scope.kb_id).where(
                    Chunk.doc_id == key[0], Chunk.chunk_index == key[3])).one()
                meta = store._meta(row, version)
                passage = row.text[:length]
                if (list(Ref.model_validate(meta).key()) != key or sha256(passage.encode()).hexdigest() != digest):
                    raise HTTPException(409, "Stale evidence")
                return dict(metadata=meta, text=passage, ranks=ranks)
            context.results = {k: list(map(restore, refs)) for k, refs in d.get("results", {}).items()}
            context.hits = list(map(restore, d.get("hits", [])))
            context.links = facets.related(context.hits)
            for key in ("missing", "answer", "verification", "replaced", "repair", "conflict"):
                if key in d:
                    setattr(context, key, d[key])
            if d.get("used") is not None:
                context.citations = citations_from_hits(context.hits)
                for item in context.citations:
                    item["used"] = item["tag"] in d["used"]

    def debit(self, lease=12, interrupt=False):
        c = self.c
        t = c.turn
        remaining = c.budget.deadline - monotonic()
        if not interrupt:
            c.budget.remaining(final=True)
        lease = min(remaining, lease)
        self.data.update(usage=dict(c.budget.used), remaining=remaining, lease=lease)
        until = runs.now() + timedelta(seconds=lease)
        with pool(settings.checkpoint_url).connection() as conn, conn.transaction():
            conn.execute("SET LOCAL statement_timeout = '1500ms'")
            result = conn.execute(
                "UPDATE chat_runs SET lease_until=%s, status=%s WHERE id=%s AND thread_id=%s "
                "AND status='active' AND epoch=%s AND lease_until > timezone('UTC', now())",
                (until, "expired" if interrupt else "active", t.run_id, t.thread_id, t.epoch))
            if result.rowcount != 1:
                raise HTTPException(409, "Stale worker")
            result = conn.execute("UPDATE graph_checkpoints SET payload=%s, expires=%s WHERE thread_id=%s",
                                  (seal(self.data), min(until + WINDOW, datetime.fromisoformat(self.data["absolute"])), t.thread_id))
            if result.rowcount != 1:
                raise HTTPException(409, "Missing thread")

    def save(self, name, update):
        c = self.c
        d = self.data
        key = sha256(json.dumps([c.turn.run_id, name, d.get("results"), d.get("answer"),
                                 d.get("repair")], sort_keys=True).encode()).hexdigest()
        if key in d["receipts"] and d["receipts"][key] != update["next_node"]:
            raise ValueError("Conflicting operation receipt")
        d["receipts"][key] = update["next_node"]
        d.update(next=update["next_node"], results={k: list(map(reference, v)) for k, v in c.results.items()},
                 hits=list(map(reference, c.hits)), missing=c.missing, answer=c.answer, conflict=c.conflict,
                 verification=c.verification, replaced=c.replaced, repair=c.repair,
                 used=[item["tag"] for item in c.citations if item["used"]] if c.citations else None)
        self.debit()
