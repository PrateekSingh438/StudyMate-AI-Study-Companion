"""Cross-encoder reranking. A bi-encoder (the embedder) is fast but compares the
query and chunk separately; a cross-encoder reads them together and scores
relevance far more accurately. We rerank the top_n candidates down to top_k."""
from .chunker import QUERY_TOKENS
from .providers import cross_encoder, forward


def rerank(query: str, hits, top_k=5):
    if not hits:
        return []
    model = cross_encoder()
    tokenizer = model.tokenizer
    ids = tokenizer.encode(query, add_special_tokens=False)
    if len(ids) > QUERY_TOKENS:
        query = tokenizer.decode(ids[:QUERY_TOKENS], skip_special_tokens=True)
        while len(tokenizer.encode(query, add_special_tokens=False)) > QUERY_TOKENS:
            query = query[:-1]
    scores = forward(model.predict, [[query, h["text"]] for h in hits])
    for h, s in zip(hits, scores):
        h["rerank_score"] = float(s)
    return sorted(hits, key=lambda h: h["rerank_score"], reverse=True)[:top_k]
