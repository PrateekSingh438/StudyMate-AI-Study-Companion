"""Word-overlap baseline for the retrieval benchmark.

Ranks the bundled documents for each question by IDF-weighted word overlap, with
no embeddings, chunking or reranking. If this scores close to the real pipeline,
the benchmark is too easy to tell retrieval methods apart.

    python -m app.eval.lexical
"""
import json
import math
import re
from pathlib import Path

from .corpus import CORPUS

STOP = set("a an the of to in is and or for on by with it its that this be are as at from which what how why "
           "when does do i my me can into than then has have will would".split())


def words(text):
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP]


def evaluate(corpus=CORPUS, questions=None, k=3):
    questions = questions or json.loads((Path(__file__).parent / "dataset.json").read_text(encoding="utf-8"))
    docs = {name: set(words(doc["text"])) for name, doc in corpus.items()}
    df = {}
    for terms in docs.values():
        for w in terms:
            df[w] = df.get(w, 0) + 1
    idf = {w: math.log(len(docs) / n) for w, n in df.items()}
    first = top = 0
    reciprocal = 0.0
    for q in questions:
        terms = set(words(q["question"]))
        ranked = sorted(docs, key=lambda name: -sum(idf[w] for w in terms & docs[name]))[:k]
        if q["gold_doc"] in ranked:
            rank = ranked.index(q["gold_doc"]) + 1
            first += rank == 1
            top += 1
            reciprocal += 1 / rank
    n = len(questions)
    return {"questions": n, "documents": len(docs), "first": first, f"top_{k}": top,
            f"hit_rate_at_{k}": round(top / n, 3), f"mrr_at_{k}": round(reciprocal / n, 3)}


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
