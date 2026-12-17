"""Page-local sentence packing with hard word and model limits."""
import re

from .providers import embedder, cross_encoder
from .store import contextual_text

QUERY_TOKENS = 96


def tokenizers():
    return embedder().tokenizer, cross_encoder().tokenizer


def _parts(words, fits):
    """Bisect oversized sentences, including punctuation-heavy OCR without spaces."""
    if fits(words):
        yield words
    elif len(words) > 1:
        mid = len(words) // 2
        yield from _parts(words[:mid], fits)
        yield from _parts(words[mid:], fits)
    else:
        word = words[0]
        if len(word) == 1:
            raise ValueError("Source prefix leaves no room for text")
        mid = len(word) // 2
        yield from _parts([word[:mid]], fits)
        yield from _parts([word[mid:]], fits)


def chunk_document(pages, source_file, doc_type, chunk_size=220, overlap=40):
    if chunk_size < 1 or overlap < 0:
        raise ValueError("Invalid chunk settings")
    dense, pair = tokenizers()
    chunks = []
    for page in pages:
        meta = dict(source_file=source_file, doc_type=doc_type, page=page["page"])

        def fits(words):
            if len(words) > chunk_size:
                return False
            text = " ".join(words)
            return (len(text) <= 8192
                    and len(dense.encode(contextual_text(text, meta), verbose=False)) <= 512
                    and len(pair.encode(text, add_special_tokens=False, verbose=False)) + QUERY_TOKENS
                    + pair.num_special_tokens_to_add(pair=True) <= 512)

        def emit(words):
            chunks.append(dict(text=" ".join(words), metadata=dict(meta, chunk_index=len(chunks))))

        current = []
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", page["text"]):
            words = sentence.split()
            for start in range(0, len(words), chunk_size):
                for part in _parts(words[start:start + chunk_size], fits):
                    if current and not fits(current + part):
                        emit(current)
                        room = min(overlap, chunk_size - len(part))
                        current = current[-room:] if room else []
                        while current and not fits(current + part):
                            current = current[len(current) // 2 + 1:]
                    current.extend(part)
        if current:
            emit(current)
    return chunks
