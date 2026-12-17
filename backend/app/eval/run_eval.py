"""Run python -m app.eval.run_eval --suite historical --offline."""
import argparse
import hashlib
import platform
import subprocess
from pathlib import Path
import os
import json
from datetime import datetime, timezone

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=["historical", "hybrid", "paired"], required=True)
    parser.add_argument("--offline", action="store_true", required=True)
    args = parser.parse_args()
    os.environ.update(STUDYMATE_ENV_FILE="", DATABASE_URL="sqlite://", GROQ_API_KEY="",
                      HF_HUB_OFFLINE="1", OMP_NUM_THREADS="2", MKL_NUM_THREADS="2")

from .legacy import chunk_document, _select_diverse
from ..rag.providers import EMBED_REV, RERANK_REV
import numpy as np

from ..config import settings
from ..rag.store import embed, embed_query, contextual_text
from ..rag.reranker import rerank
from .corpus import CORPUS

# Retrieval settings for the eval (top_k is the "k" in the metrics). top_n
# mirrors the production wide-pool-then-rerank setting so the eval measures the
# real pipeline.
TOP_N = settings.retrieve_candidates
TOP_K = 3
# Ablation grid. Sizes must stay inside the embedder/reranker 512-TOKEN windows
# (~220 words max), otherwise the models silently truncate and the comparison
# measures truncation, not chunking.
CHUNK_SIZES = [120, 220]
RERANKER_OPTIONS = [True, False]

HERE = Path(__file__).parent
DATASET_PATH = HERE / "dataset.json"


def load_dataset():
    with open(DATASET_PATH, encoding="utf-8") as f:
        return json.load(f)


def build_index(chunk_size: int):
    """Chunk the corpus at chunk_size and embed it into an in-memory index.
    Returns ((items, matrix), gold_chunk_counts), where items[i] aligns with row i
    of the normalized embedding matrix, so cosine similarity is just a dot product."""
    items, embs = [], []
    gold_counts: dict[str, int] = {}
    for doc_id, (fname, meta) in enumerate(CORPUS.items()):
        pages = [{"page": 1, "text": meta["text"]}]
        chunks = chunk_document(pages, fname, meta["doc_type"], chunk_size=chunk_size)
        gold_counts[fname] = len(chunks)
        ctx = [contextual_text(c["text"], c["metadata"]) for c in chunks]
        for c, vec in zip(chunks, embed(ctx)):
            items.append({"id": f"{doc_id}_{c['metadata']['chunk_index']}",
                          "text": c["text"],
                          "metadata": {**c["metadata"], "doc_id": doc_id}})
            embs.append(vec)
    matrix = np.array(embs, dtype=np.float32) if embs else np.zeros((0, 1), dtype=np.float32)
    return (items, matrix), gold_counts


def search(index, query: str, use_reranker: bool):
    items, matrix = index
    if matrix.shape[0] == 0:
        return []
    q = np.asarray(embed_query(query), dtype=np.float32)
    sims = matrix @ q  # embeddings are normalized -> dot product == cosine similarity
    order = np.argsort(-sims)[:TOP_N]
    hits = [{"id": items[i]["id"], "text": items[i]["text"],
             "metadata": items[i]["metadata"], "score": float(sims[i])} for i in order]
    if not use_reranker:
        return hits[:TOP_K]
    # Rerank the whole pool then pick a diverse top_k — same as production.
    ranked = rerank(query, hits, top_k=len(hits))
    return _select_diverse(ranked, TOP_K)


def retrieval_metrics(index, gold_counts, dataset, use_reranker):
    ranks = []
    hit_sum = recall_sum = precision_sum = mrr_sum = 0.0
    for item in dataset:
        gold = item["gold_doc"]
        hits = search(index, item["question"], use_reranker)
        gold_in_topk = [i for i, h in enumerate(hits) if h["metadata"]["source_file"] == gold]
        ranks.append(gold_in_topk[0]+1 if gold_in_topk else 0)
        hit_sum += 1.0 if gold_in_topk else 0.0
        # Denominator capped at k: only k slots exist, so a doc with more chunks
        # than k must not be unreachable-by-definition. Without the cap, larger
        # chunk sizes (fewer chunks per doc) win the metric automatically.
        total_gold = max(1, min(TOP_K, gold_counts.get(gold, 1)))
        recall_sum += min(1.0, len(gold_in_topk) / total_gold)
        # Context precision: how much of what we hand the LLM is on-topic.
        precision_sum += len(gold_in_topk) / len(hits) if hits else 0.0
        mrr_sum += 1.0 / (gold_in_topk[0] + 1) if gold_in_topk else 0.0
    n = len(dataset)
    return {"ranks": ranks, "hit_rate_at_k": hit_sum / n, "recall_at_k": recall_sum / n,
            "context_precision_at_k": precision_sum / n, "mrr": mrr_sum / n}


def run():
    dataset = load_dataset()
    print(f"Evaluating {len(dataset)} questions over {len(CORPUS)} documents "
          f"(k={TOP_K}, top_n={TOP_N})\n")
    runs = []
    for chunk_size in CHUNK_SIZES:
        index, gold_counts = build_index(chunk_size)
        total_chunks = sum(gold_counts.values())
        print(f"chunk_size={chunk_size}: {total_chunks} chunks in index")
        for use_reranker in RERANKER_OPTIONS:
            rm = retrieval_metrics(index, gold_counts, dataset, use_reranker)
            faith = None
            run_result = {
                "ranks": rm["ranks"], "chunks": total_chunks,
                "config": {"chunk_size": chunk_size, "use_reranker": use_reranker},
                "recall_at_k": rm["recall_at_k"],
                "context_precision_at_k": rm["context_precision_at_k"],
                "hit_rate_at_k": rm["hit_rate_at_k"],
                "mrr": rm["mrr"],
                "faithfulness": faith,
            }
            runs.append(run_result)
            faith_txt = "skipped" if faith is None else f"{faith:.3f}"
            print(f"  reranker={use_reranker!s:5}  "
                  f"recall@{TOP_K}={rm['recall_at_k']:.3f}  "
                  f"precision@{TOP_K}={rm['context_precision_at_k']:.3f}  "
                  f"hit@{TOP_K}={rm['hit_rate_at_k']:.3f}  "
                  f"MRR={rm['mrr']:.3f}  faithfulness={faith_txt}")

    return runs


def publish(suite):
    hashes = json.loads((HERE / "baseline.json").read_text())
    for name, expected in hashes.items():
        if hashlib.sha256((HERE / name).read_text(encoding="utf8").encode()).hexdigest() != expected:
            raise ValueError(f"Frozen input changed: {name}")
    for key in ("embed_model", "rerank_model", "contextual_embeddings", "retrieve_candidates",
                "retrieve_top_k", "rerank_score_floor", "dedup_jaccard"):
        if getattr(settings, key) != type(settings).model_fields[key].default:
            raise ValueError(f"Restore default {key}")
    if suite == "paired":
        import asyncio
        from .paired import evaluate
        result = dict(version=1, suite=suite, seed=438, offline=True, human_review=False,
                      commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                      generated_at=datetime.now(timezone.utc).isoformat(), platform=platform.system(),
                      threads=2, embed_rev=EMBED_REV, rerank_rev=RERANK_REV, candidates=40, floor=-8,
                      **asyncio.run(evaluate()))
        with open(f"paired-v1-{result['commit'][:8]}-{datetime.now().strftime('%H%M%S')}.json", "x") as out:
            json.dump(result, out, indent=2)
        return
    from .sql_suite import measure
    result = dict(version=1, suite=suite, hashes=hashes, k=3, candidates=TOP_N,
                  commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                  generated_at=datetime.now(timezone.utc).isoformat(), platform=platform.system(),
                  threads=2, python=platform.python_version(), documents=len(CORPUS),
                  num_questions=len(load_dataset()), embed=settings.embed_model, embed_rev=EMBED_REV,
                  rerank=settings.rerank_model, rerank_rev=RERANK_REV, overlap=40,
                  contextual=True, prompt=None, judge=None, runs=run() if suite == "historical" else measure(load_dataset()))
    with open(f"{suite}-v1-{result['commit'][:8]}-{datetime.now().strftime('%H%M%S')}.json", "x") as out:
        json.dump(result, out, indent=2)


if __name__ == "__main__":
    publish(args.suite)
