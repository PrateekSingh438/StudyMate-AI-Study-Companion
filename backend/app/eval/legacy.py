"""Split page text into overlapping chunks that respect sentence boundaries.
Word-window chunking cuts mid-sentence, which leaves dangling half-claims at
chunk edges; packing whole sentences keeps each chunk self-contained, which
helps both the embedder and the reranker judge it. Overlap (carried as whole
trailing sentences) preserves context that would otherwise be lost at a chunk
boundary. chunk_size/overlap are tunable — this is what you ablate in evaluation.

chunk_size is in WORDS and must stay well inside the embedder's and reranker's
512-TOKEN windows (a word is ~1.3-1.5 wordpiece tokens, so ~220 words ≈ 300-330
tokens). Anything past the token window is silently truncated by the models and
becomes invisible to dense retrieval."""
import re

# A sentence ends at ./!/? (with optional closing quotes/brackets) followed by
# whitespace, or at a newline (headings and OCR'd lines rarely carry a period).
_SENT_SPLIT = re.compile(r"(?<=[.!?])[\"')\]]*\s+|\n+")


def _clean(t: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def _sentences(text: str, chunk_size: int):
    """Split into sentences; any single 'sentence' longer than chunk_size words
    (tables, OCR runs with no punctuation) is hard-split so it can't produce an
    oversized chunk that the models would silently truncate."""
    out = []
    for s in _SENT_SPLIT.split(text):
        words = s.split()
        if not words:
            continue
        for i in range(0, len(words), chunk_size):
            out.append(words[i:i + chunk_size])
    return out


def chunk_document(pages, source_file, doc_type, chunk_size=220, overlap=40):
    chunks, idx = [], 0
    for p in pages:
        text = _clean(p["text"])
        if not text:
            continue
        sents = _sentences(text, chunk_size)
        cur, cur_len = [], 0  # current chunk as a list of sentence word-lists
        i = 0
        while i < len(sents):
            s = sents[i]
            if cur and cur_len + len(s) > chunk_size:
                chunks.append({
                    "text": " ".join(w for sent in cur for w in sent),
                    "metadata": {"source_file": source_file, "doc_type": doc_type,
                                 "page": p["page"], "chunk_index": idx},
                })
                idx += 1
                # Overlap: start the next chunk with the trailing sentences of
                # this one, up to ~overlap words, so boundary context survives.
                tail, tail_len = [], 0
                for sent in reversed(cur):
                    if tail_len + len(sent) > overlap:
                        break
                    tail.insert(0, sent)
                    tail_len += len(sent)
                cur, cur_len = tail, tail_len
            cur.append(s)
            cur_len += len(s)
            i += 1
        if cur:
            chunks.append({
                "text": " ".join(w for sent in cur for w in sent),
                "metadata": {"source_file": source_file, "doc_type": doc_type,
                             "page": p["page"], "chunk_index": idx},
            })
            idx += 1
    return chunks




def _tokens(text: str) -> set:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _select_diverse(hits, top_k):
    """MMR-lite: walk the reranked list (best first) and keep a chunk only if it
    isn't a near-duplicate of one already kept (word-overlap Jaccard above
    0.8). If diversity leaves us short of top_k, backfill with
    the highest-scoring skipped chunks so the prompt still gets top_k sources."""
    kept, kept_tokens, skipped = [], [], []
    for h in hits:
        toks = _tokens(h["text"])
        is_dup = any(
            (len(toks & kt) / len(toks | kt) if (toks or kt) else 0.0) > 0.8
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
