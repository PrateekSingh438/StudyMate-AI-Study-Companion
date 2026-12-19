"""Vector storage backed by Postgres (pgvector). Each chunk is a row in the
`chunks` table tagged with its knowledge base, so users' data stays isolated via a
`kb_id` filter. Embeddings are normalized, so cosine distance ranks by semantic
similarity and `score = 1 - distance` is the cosine similarity.

Keeping vectors in Postgres (instead of an on-disk Chroma store) means they
persist across container rebuilds — the DB is the single source of truth, so the
document records and their vectors can't drift out of sync.

The embedder is a module-level singleton: the model loads once per process. Each
function opens its own short-lived session since callers don't pass one in."""
import json
import re
import numpy as np
from sqlalchemy import select, func, text as sa_text
from .providers import embedder, forward
from ..config import settings
from ..database import SessionLocal, is_postgres
from ..models import Chunk, Document


# bge-*-v1.5 models are trained with an instruction prefix on the QUERY side of
# short-query -> passage retrieval (passages are embedded bare). Skipping it
# measurably hurts retrieval, so queries get it and documents don't.
_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def embed(texts):
    return forward(embedder().encode, texts, normalize_embeddings=True).tolist()


def contextual_text(text: str, metadata: dict) -> str:
    """Anthropic-style contextual embeddings (lite). Prepend a short source
    descriptor (document title + page) so a chunk whose wording is locally
    generic ("this runs in O(n)") still carries document-level context into its
    vector — which is what lets retrieval tell two similar passages apart. Free:
    no extra LLM call, unlike Anthropic's per-chunk generated context. Only the
    EMBEDDED text is contextualized; the stored/displayed text stays raw, so
    citations and the prompt are unaffected. Queries are embedded bare."""
    if not settings.contextual_embeddings:
        return text
    title = metadata["source_file"].rsplit(".", 1)[0].replace("_", " ").strip()[:80]
    page = metadata.get("page")
    prefix = f"{title}, page {page}. " if page else f"{title}. "
    return prefix + text


def embed_query(query: str):
    prefix = _QUERY_PREFIX if "bge" in settings.embed_model.lower() else ""
    return forward(embedder().encode, [prefix + query], normalize_embeddings=True).tolist()[0]


def _active(kb_id, *extra):
    return (select(Chunk, Document.source_version, *extra)
            .join(Document, Document.id == Chunk.doc_id)
            .where(Chunk.kb_id == kb_id, Document.kb_id == kb_id,
                   Chunk.index_version == Document.active_index))


def _meta(c: Chunk, source_version) -> dict:
    return {"source_version": source_version, "index_version": c.index_version,
            "source_file": c.source_file, "doc_type": c.doc_type,
            "page": c.page, "chunk_index": c.chunk_index, "doc_id": c.doc_id}


def build_chunks(kb_id: int, doc_id: int, chunks):
    embeddings = embed([contextual_text(c["text"], c["metadata"]) for c in chunks])
    rows = []
    for c, emb in zip(chunks, embeddings, strict=True):
        m = c["metadata"]
        rows.append(Chunk(
            index_version=2, chunk_uid=f"{doc_id}_v2_{m['chunk_index']}",
            kb_id=kb_id, doc_id=doc_id, text=c["text"],
            source_file=m["source_file"], doc_type=m["doc_type"],
            page=m["page"], chunk_index=m["chunk_index"], embedding=emb,
        ))
    return rows


def _as_vec(embedding) -> np.ndarray:
    """SQLite has no vector type, so pgvector's column round-trips as a string
    ("[0.1,0.2,...]"); Postgres returns a real array. Normalize both to numpy."""
    if isinstance(embedding, str):
        return np.asarray(json.loads(embedding), dtype=np.float32)
    return np.asarray(embedding, dtype=np.float32)


def _vector_search_local(kb_id: int, q, top_n, doc_type):
    """SQLite fallback for dense search: brute-force cosine over the KB's chunks
    in numpy. Local-dev KBs are small, so a full scan is fine; embeddings are
    normalized at write time, so dot product == cosine similarity. Mirrors the
    sparse leg's BM25 fallback in hybrid.py."""
    db = SessionLocal()
    try:
        stmt = _active(kb_id)
        if doc_type:
            stmt = stmt.where(Chunk.doc_type == doc_type)
        rows = db.execute(stmt.order_by(Chunk.id)).all()
    finally:
        db.close()
    if not rows:
        return []
    matrix = np.stack([_as_vec(c.embedding) for c, _ in rows])
    sims = matrix @ np.asarray(q, dtype=np.float32)
    order = np.argsort(-sims, kind="stable")[:top_n]
    return [{"id": rows[i][0].chunk_uid, "text": rows[i][0].text,
             "metadata": _meta(*rows[i]), "score": float(sims[i])} for i in order]


def vector_search(kb_id: int, query: str, top_n=10, doc_type=None):
    q = embed_query(query)
    if not is_postgres():
        return _vector_search_local(kb_id, q, top_n, doc_type)
    db = SessionLocal()
    try:
        dist = Chunk.embedding.cosine_distance(q).label("dist")
        stmt = _active(kb_id, dist)
        if doc_type:
            stmt = stmt.where(Chunk.doc_type == doc_type)
        # Filter before ranking small scopes. HNSW applies filters after
        # scanning, so retry short approximate pools with an exact scan.
        small = db.scalar(select(func.count()).select_from(
            stmt.with_only_columns(Chunk.id).limit(1001).subquery())) <= 1000
        exact = stmt.order_by(dist + 0, Chunk.id).limit(top_n)
        rows = db.execute(exact if small else stmt.order_by(dist).limit(top_n)).all()
        if not small and len(rows) < top_n:
            rows = db.execute(exact).all()
        return [{"id": c.chunk_uid, "text": c.text, "metadata": _meta(c, version),
                 "score": 1.0 - float(d)}
                for c, version, d in rows]
    finally:
        db.close()


def keyword_search(kb_id: int, query: str, top_n=10, doc_type=None):
    """Sparse retrieval via Postgres full-text search (GIN-indexed, see
    database._ensure_text_index). Terms are OR'd so a long natural-language
    question still matches chunks containing any keyword, like BM25 would.
    Returns [] for queries that reduce to stopwords."""
    terms = " | ".join(sorted(set(re.findall(r"[^\W_]+", query.lower())))[:128])
    if not terms:
        return []
    db = SessionLocal()
    try:
        tsv = func.to_tsvector(sa_text("'english'"), Chunk.text)
        tsq = func.to_tsquery(sa_text("'english'"), terms)
        rank = func.ts_rank(tsv, tsq).label("rank")
        stmt = _active(kb_id, rank).where(tsv.op("@@")(tsq))
        if doc_type:
            stmt = stmt.where(Chunk.doc_type == doc_type)
        stmt = stmt.order_by(rank.desc(), Chunk.id).limit(top_n)
        return [{"id": c.chunk_uid, "text": c.text, "metadata": _meta(c, version),
                 "score": float(r)}
                for c, version, r in db.execute(stmt).all()]
    finally:
        db.close()


def get_chunks(kb_id: int, doc_type=None, limit=None):
    """Fetch stored chunks (no query) — used to analyze a KB's material, e.g.
    mining all exam-paper chunks for topic frequency."""
    db = SessionLocal()
    try:
        stmt = _active(kb_id)
        if doc_type:
            stmt = stmt.where(Chunk.doc_type == doc_type)
        if limit:
            stmt = stmt.limit(limit)
        return [{"id": c.chunk_uid, "text": c.text, "metadata": _meta(c, version)}
                for c, version in db.execute(stmt.order_by(Chunk.id)).all()]
    finally:
        db.close()
