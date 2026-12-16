"""Load model weights once, only on first use. Tests can inject either factory."""
from functools import lru_cache
from threading import Lock

from ..config import settings

_lock = Lock()


@lru_cache
def _load(kind):
    if kind == "embed":
        from sentence_transformers import SentenceTransformer
        return SentenceTransformer(settings.embed_model)
    from sentence_transformers import CrossEncoder
    return CrossEncoder(settings.rerank_model)


def embedder():
    with _lock:
        return _load("embed")


def cross_encoder():
    with _lock:
        return _load("rerank")
