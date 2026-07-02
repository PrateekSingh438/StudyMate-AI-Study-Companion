"""Retrieval pipeline: (hybrid dense+sparse | dense-only) candidate search ->
cross-encoder rerank over the WHOLE pool -> relevance floor -> diverse top_k.
The use_hybrid and use_reranker flags let the eval harness measure each stage.

Two accuracy levers live here:
  * Wide candidate pool, then rerank. Vector/keyword search is a cheap, lossy
    filter; the cross-encoder is the accurate judge. So we hand the reranker a
    large pool (settings.retrieve_candidates) and let it choose, rather than
    pre-truncating to top_k and hoping the cheap stage got the order right.
  * Diversity. Adjacent/overlapping chunks can all score well yet restate the
    same passage; _select_diverse drops near-duplicates so the top_k carry
    distinct information.

The relevance floor turns "no good source exists" into an empty result instead of
five barely-related chunks, so callers can answer "not found" deterministically
rather than trusting the LLM to notice the context is garbage.

Observability: every retrieve() emits one JSON line on the "rag.trace" logger —
stage timings, candidate counts, and what the floor/dedup dropped — so any answer
can be explained after the fact ("why these sources?") without a debugger."""
import json
import logging
import re
import time

from ..config import settings
from .store import vector_search
from .hybrid import hybrid_search
from .reranker import rerank

trace_logger = logging.getLogger("rag.trace")


def _tokens(text: str) -> set:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _select_diverse(hits, top_k):
    """MMR-lite: walk the reranked list (best first) and keep a chunk only if it
    isn't a near-duplicate of one already kept (word-overlap Jaccard above
    settings.dedup_jaccard). If diversity leaves us short of top_k, backfill with
    the highest-scoring skipped chunks so the prompt still gets top_k sources."""
    kept, kept_tokens, skipped = [], [], []
    for h in hits:
        toks = _tokens(h["text"])
        is_dup = any(
            (len(toks & kt) / len(toks | kt) if (toks or kt) else 0.0) > settings.dedup_jaccard
            for kt in kept_tokens
        )
        if is_dup:
            skipped.append(h)
            continue
        kept.append(h)
        kept_tokens.append(toks)
        if len(kept) == top_k:
            return kept
    return (kept + skipped)[:top_k]


def retrieve(kb_id, query, top_n=None, top_k=None, use_reranker=True, doc_type=None, use_hybrid=True):
    top_n = top_n or settings.retrieve_candidates
    top_k = top_k or settings.retrieve_top_k
    trace = {"kb_id": kb_id, "query": query[:120], "hybrid": use_hybrid,
             "reranker": use_reranker}
    t0 = time.perf_counter()
    if use_hybrid:
        hits = hybrid_search(kb_id, query, top_n=top_n, doc_type=doc_type)
    else:
        hits = vector_search(kb_id, query, top_n=top_n, doc_type=doc_type)
    trace["search_ms"] = round((time.perf_counter() - t0) * 1000)
    trace["candidates"] = len(hits)
    if not use_reranker:
        trace["returned"] = min(len(hits), top_k)
        trace_logger.info(json.dumps(trace))
        return hits[:top_k]
    # Rerank the entire candidate pool, drop clearly-irrelevant chunks, then pick
    # a diverse top_k from what survives.
    t1 = time.perf_counter()
    ranked = rerank(query, hits, top_k=len(hits))
    trace["rerank_ms"] = round((time.perf_counter() - t1) * 1000)
    survived = [h for h in ranked if h["rerank_score"] >= settings.rerank_score_floor]
    trace["floor_dropped"] = len(ranked) - len(survived)
    final = _select_diverse(survived, top_k)
    trace["dedup_dropped"] = len(survived) - len(final) if len(survived) > top_k else 0
    trace["returned"] = len(final)
    if final:
        trace["top_score"] = round(final[0]["rerank_score"], 3)
    trace_logger.info(json.dumps(trace))
    return final


# --- Bounded iterative retrieval (agentic retry) ---------------------------
# When the relevance floor empties the result, the query wording — not the KB —
# is often the problem (abbreviations, exam shorthand, typos). Before giving up,
# reformulate ONCE with the fast LLM and search again. One retry, never more, so
# latency and free-tier cost stay bounded; a rewrite failure degrades to the
# original "not found" behavior.

_BROADEN_SYSTEM = (
    "You rewrite search queries for a student's study-notes search engine. The "
    "first search returned nothing. Rewrite the query with different wording: "
    "expand abbreviations, fix likely typos, and use the standard textbook term "
    "for the concept. Keep it short. Output ONLY the rewritten query."
)


def retrieve_with_retry(kb_id, query, **kwargs):
    """retrieve(), plus one bounded query reformulation when the floor leaves
    nothing. Returns (hits, info) where info records whether the retry ran and
    which query produced the final hits — surfaced in the trace log and usable
    by callers (e.g. exam-link lookup wants the query that actually worked)."""
    hits = retrieve(kb_id, query, **kwargs)
    info = {"final_query": query, "retried": False}
    if hits:
        return hits, info
    from .llm import chat  # lazy: keeps retrieval-only callers (eval) LLM-free
    try:
        alt = chat(
            [{"role": "system", "content": _BROADEN_SYSTEM},
             {"role": "user", "content": query}],
            temperature=0.0, max_tokens=60).strip().strip('"')
    except Exception:
        trace_logger.info(json.dumps({"kb_id": kb_id, "retry": "rewrite_failed"}))
        return hits, info
    if alt and alt.lower() != query.lower():
        hits = retrieve(kb_id, alt, **kwargs)
        info = {"final_query": alt, "retried": True}
        trace_logger.info(json.dumps(
            {"kb_id": kb_id, "retry": "reformulated", "alt_query": alt[:120],
             "recovered": len(hits)}))
    return hits, info
