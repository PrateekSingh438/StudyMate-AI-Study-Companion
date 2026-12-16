"""One synthetic course, in a throwaway schema. Never use the application URL."""
from contextlib import contextmanager
import os
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

import numpy as np
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from .. import database
from ..models import Document, KnowledgeBase
from ..rag import chunker, retriever, store
from ..rag.providers import cross_encoder, embedder
from . import legacy
from .corpus import CORPUS


@contextmanager
def isolated():
    url = make_url(os.environ["STUDYMATE_TEST_POSTGRES_URL"])
    if (url.drivername != "postgresql" or url.host != "127.0.0.1"
            or url.database != "studymate_test" or url.query):
        raise ValueError("Expected disposable PostgreSQL on 127.0.0.1/studymate_test")
    admin = create_engine(url)
    schema = "eval_" + uuid4().hex
    with admin.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.execute(CreateSchema(schema))
    engine = create_engine(url, connect_args={"options": f"-csearch_path={schema},public"})
    original = database.engine
    try:
        database.engine = engine
        database.SessionLocal.configure(bind=engine)
        database.init_db()
        yield engine
    finally:
        database.engine = original
        database.SessionLocal.configure(bind=original)
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(DropSchema(schema, cascade=True))
        admin.dispose()


def seed():
    # Only share reranker predictions between arms when every input is identical.
    with database.SessionLocal.begin() as db:
        course = KnowledgeBase(name="Bundled")
        db.add(course)
        db.flush()
        for name, meta in CORPUS.items():
            doc = Document(filename=name, doc_type=meta["doc_type"], kb_id=course.id,
                           active_index=2, status="ready")
            db.add(doc)
            db.flush()
            args = ([dict(page=1, text=meta["text"])], name, doc.doc_type)
            chunks = chunker.chunk_document(*args)
            if chunks != legacy.chunk_document(*args) or len(chunks) != 1:
                raise ValueError("Control needs separate indexing")
            db.add_all(store.build_chunks(course.id, doc.id, chunks))
        return course.id


def rank(hits, gold):
    return next((i for i, h in enumerate(hits, 1) if h["metadata"]["source_file"] == gold), 0)


def measure(dataset):
    with isolated() as engine:
        kb = seed()
        with engine.connect() as conn:
            pgvector = conn.scalar(text("SELECT extversion FROM pg_extension WHERE extname='vector'"))
        dense, pair = embedder().tokenizer, cross_encoder().tokenizer
        for hit in store.get_chunks(kb):
            passage = hit["text"]
            if (len(dense.encode(store.contextual_text(passage, hit["metadata"]))) > 512
                    or len(pair.encode(passage, add_special_tokens=False)) + 99 > 512):
                raise ValueError("Truncated passage")
        ranks, control, candidates, exact, failed, empty, times = [], [], [], [], [], [], []
        for i, case in enumerate(dataset, 1):
            query, gold = case["question"], case["gold_doc"]
            if len(pair.encode(query, add_special_tokens=False)) > 96:
                raise ValueError("Control needs separate reranking")
            reference = store._vector_search_local(kb, store.embed_query(query), 40, None)
            start = perf_counter()
            try:
                with patch.object(retriever, "rerank", wraps=retriever.rerank) as spy:
                    hits = retriever.retrieve(kb, query)
                pool = spy.call_args.args[1]
                if not hits:
                    empty.append(i)
            except Exception as exc:
                print("Failure", i, type(exc).__name__)
                failed.append(i)
                pool = hits = []
            times.append(perf_counter() - start)
            # At 18 < 40 the entire corpus reaches the cross encoder. Verify
            # equivalence before replaying Phase 1 selection on the same scores.
            if pool and {h["id"] for h in pool} != {h["id"] for h in reference}:
                raise ValueError("Pool mismatch, run control separately")
            ranked = sorted((h for h in pool if h["rerank_score"] >= -8),
                            key=lambda h: -h["rerank_score"])
            control.append(rank(legacy._select_diverse(ranked, 5), gold))
            ranks.append(rank(hits, gold))
            candidates.append(rank(pool, gold))
            exact.append(rank(reference, gold))
            if i % 10 == 0:
                print("Measured", i)
        n = len(dataset)
        return [dict(course="bundled", scan="filtered exact pgvector + English FTS / RRF",
                     pgvector=pgvector, floor=-8, jaccard=0.8, rrf=60, chunks=len(CORPUS),
                     config=dict(chunk_size=220, use_reranker=True), ranks=ranks,
                     control_ranks=control, candidate_ranks=candidates, exact_dense_ranks=exact,
                     candidate_recall=sum(bool(r) for r in candidates)/n,
                     hit_rate_at_k=sum(0 < r <= 3 for r in ranks)/n,
                     mrr=sum(1/r for r in ranks if 0 < r <= 3)/n,
                     hit_at_5=sum(bool(r) for r in ranks)/n, failed=failed, empty=empty,
                     first_seconds=times[0], warm_seconds=np.percentile(times[1:], [50, 95]).tolist())]
