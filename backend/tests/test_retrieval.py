from types import SimpleNamespace

import pytest

from app.rag import chunker, hybrid, retriever, store
from app.rag.query_router import route
from app.routers import chat

pytestmark = [pytest.mark.fast, pytest.mark.retrieval]


def test_overlap_overflow():
    text = "first " * 39 + "end. " + "compound_identifier " * 220
    chunks = chunker.chunk_document([dict(page=1, text=text)], "notes.pdf", "notes")
    assert max(len(c["text"].split()) for c in chunks) <= 220
    assert sum(c["text"].count("compound_identifier") for c in chunks) >= 220


def test_pages_and_token_windows():
    text = "Σ(x²+y²)=λ" * 300 + " OCR" * 600
    chunks = chunker.chunk_document([dict(page=2, text=text), dict(page=7, text="last")],
                                    "λ_" * 300 + ".pdf", "notes")
    assert chunks[-1]["text"] == "last" and chunks[-1]["metadata"]["page"] == 7
    assert "".join(c["text"] for c in chunks).count("λ") >= 300
    for i, chunk in enumerate(chunks):
        assert chunk["metadata"]["chunk_index"] == i
        assert len(store.contextual_text(chunk["text"], chunk["metadata"])) + 2 <= 512
        assert len(chunk["text"]) + 99 <= 512


def test_duplicates():
    hits = [dict(text=t) for t in ["α", "α", "β"]]
    assert retriever._select_diverse(hits, 5) == [hits[0], hits[2]]


def test_routes(monkeypatch):
    assert route("Recap our chat and compare BFS and DFS") == "retrieval"
    assert route("Recap our chat!") == route("Hi") == "conversational"
    monkeypatch.setattr(chat, "chat", lambda *a, **kw: "rewritten")
    prior = [SimpleNamespace(role="user", content="Define BFS")]
    assert chat._retrieval_query("Explain hashing", prior) == "Explain hashing"
    assert chat._retrieval_query("Explain that", prior) == "rewritten"


def test_sparse(monkeypatch):
    monkeypatch.setattr(hybrid, "get_chunks", lambda *a, **kw: [dict(text="!!!")])
    assert hybrid._tok("Ω42") == ["ω42"]
    assert hybrid._sparse_search(1, "abc", 5, None) == []
