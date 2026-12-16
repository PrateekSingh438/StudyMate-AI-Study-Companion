"""Run with python -m app.eval.windows after caching both pinned models."""
import os

os.environ.update(HF_HUB_OFFLINE="1", STUDYMATE_ENV_FILE="", DATABASE_URL="sqlite://",
                  OMP_NUM_THREADS="2", GROQ_API_KEY="")

from ..rag.chunker import chunk_document, tokenizers
from ..rag.store import contextual_text


def check():
    dense, pair = tokenizers()
    samples = ["first " * 39 + "end. " + "compound_identifier " * 220,
               "λ=Σ(x²+y²)" * 600, "OCR_" * 3000, "def f(x): return x+1 " * 500]
    for text in samples:
        rows = chunk_document([dict(text=text, page=7)], "λ_" * 200 + ".pdf", "notes")
        assert rows
        for row in rows:
            passage = row["text"]
            assert len(passage.split()) <= 220
            assert len(dense.encode(contextual_text(passage, row["metadata"]))) <= 512
            assert len(pair.encode("a " * 96, text_pair=passage)) <= 512
        print(len(rows), "chunks passed")


if __name__ == "__main__":
    check()
