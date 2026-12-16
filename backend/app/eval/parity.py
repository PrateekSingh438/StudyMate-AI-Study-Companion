"""Run python -m app.eval.parity --offline with cached models and disposable pgvector."""
import argparse
import asyncio
from collections import defaultdict
import json
import os
import random
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", required=True)
    parser.parse_args()
    os.environ.update(STUDYMATE_ENV_FILE="", DATABASE_URL="sqlite://", GROQ_API_KEY="",
                      HF_HUB_OFFLINE="1", OMP_NUM_THREADS="2", MKL_NUM_THREADS="2")

import numpy as np

from ..agent.budgets import encoding
from ..database import SessionLocal
from ..models import ChatRun, KnowledgeBase, User
from ..rag import llm
from ..routers.chat import _stream
from ..schemas import ChatRequest
from ..services import chat_runs
from .run_eval import load_dataset
from .sql_suite import isolated, seed


class Stream(list):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


def create(**kw):
    # Only the provider is synthetic. Fail on a planner or another unexpected operation.
    obj = SimpleNamespace
    usage = obj(prompt_tokens=500, completion_tokens=30)
    if kw["stream"] and kw["max_completion_tokens"] == 650:
        delta = obj(content="Offline answer [S1]")
        return Stream([obj(choices=[obj(delta=delta, finish_reason="stop")], usage=usage)])
    if kw.get("response_format") and kw["max_completion_tokens"] == 300:
        msg = obj(content='{"verdict":"pass","unsupported":[]}')
        return obj(choices=[obj(finish_reason="stop", message=msg)], usage=usage)
    raise AssertionError("Unexpected provider operation")


async def connected():
    return False


async def replay(kb, uid):
    print("Tokenizer", "o200k_base" if encoding() else "UTF-8 fallback", flush=True)
    rng = random.Random(438)
    cases = list(enumerate(load_dataset(), 1))
    rng.shuffle(cases)
    timings = defaultdict(list)
    ranks = {}
    for i, row in cases:
        outputs = []
        for graph in rng.sample([False, True], 2):
            with SessionLocal.begin() as db:
                db.get(KnowledgeBase, kb).graph_enabled = graph
            body = ChatRequest(question=row["question"])
            start = perf_counter()
            turn = chat_runs.admit(uid, 0, kb, body)
            frames = []
            async for frame in _stream(SimpleNamespace(is_disconnected=connected), turn,
                                       turn.request_id, body.question, llm.DEFAULT_MODEL):
                frames.append(json.loads(frame.removeprefix("data: ")))
                if len(frames) == 1:
                    first = perf_counter() - start
            elapsed = perf_counter() - start
            assert [e["type"] for e in frames] == ["token", "done"], (i, graph)
            done = frames[-1]
            for key in ("run_id", "message_id", "conversation_id"):
                del done[key]
            with SessionLocal() as db:
                run = db.get(ChatRun, turn.run_id)
                usage = json.loads(run.usage)
                assert run.graph == graph and run.status == "completed"
                assert usage["calls"] == 2 and usage["searches"] == 2, (i, usage, done["verification"])
            assert done["verification"]["verdict"] == "pass"
            outputs.append((frames, usage))
            timings["graph" if graph else "direct"].append((first, elapsed))
        assert outputs[0] == outputs[1], i
        ranks[i] = next((j for j, c in enumerate(done["citations"], 1)
                         if c["source_file"] == row["gold_doc"]), 0)
        if len(ranks) % 10 == 0:
            print("Matched", len(ranks), flush=True)
    print("Seed 438, pairs", len(ranks), "hit@3", sum(0 < r <= 3 for r in ranks.values()),
          "outside top three", sorted(i for i, r in ranks.items() if not 0 < r <= 3))
    assert len(ranks) == 86 and all(ranks.values())
    assert sorted(i for i, r in ranks.items() if r > 3) == [12, 46]
    for name, times in timings.items():
        print(name, "first (TTFT, done)", times[0], "warm p50/p95",
              np.percentile(times[1:], [50, 95], axis=0).tolist())


if __name__ == "__main__":
    with isolated():
        kb = seed()
        with SessionLocal.begin() as db:
            owner = User(email="offline@example.org", hashed_password="unused")
            db.add(owner)
            db.flush()
            uid = owner.id
            db.get(KnowledgeBase, kb).owner_id = uid
        # Avoid benchmarking quota windows across 172 isolated local turns.
        with (patch.object(llm, "_client", return_value=SimpleNamespace(
                chat=SimpleNamespace(completions=SimpleNamespace(create=create)))),
              patch.object(llm, "reserve_provider"), patch.object(llm, "settle_provider"),
              patch.object(chat_runs, "charge_in")):
            asyncio.run(replay(kb, uid))
