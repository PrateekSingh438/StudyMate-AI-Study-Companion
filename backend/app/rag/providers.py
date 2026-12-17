"""Load model weights once, only on first use. Tests can inject either factory."""
from functools import lru_cache
from threading import Lock

from ..config import settings

EMBED_REV = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
RERANK_REV = "c5ee24cb16019beea0893ab7796b1df96625c6b8"
_lock = Lock()
_forward = Lock()


def forward(operation, *args, **kwargs):
    with _forward:
        return operation(*args, **kwargs)


@lru_cache
def pair_tokenizer():
    from transformers import AutoTokenizer
    revision = RERANK_REV if settings.rerank_model == type(settings).model_fields["rerank_model"].default else None
    return AutoTokenizer.from_pretrained(settings.rerank_model, revision=revision)


@lru_cache
def _threads():
    import torch
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)


@lru_cache
def _load(kind):
    _threads()
    defaults = type(settings).model_fields
    if kind == "embed":
        from sentence_transformers import SentenceTransformer
        model = settings.embed_model
        revision = EMBED_REV if model == defaults["embed_model"].default else None
        return SentenceTransformer(model, revision=revision)
    from sentence_transformers import CrossEncoder
    model = settings.rerank_model
    revision = RERANK_REV if model == defaults["rerank_model"].default else None
    return CrossEncoder(model, revision=revision)


def embedder():
    with _lock:
        return _load("embed")


def cross_encoder():
    with _lock:
        return _load("rerank")
