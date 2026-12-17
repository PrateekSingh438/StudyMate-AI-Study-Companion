"""Paired synthetic diagnostic. Real SQL search, deterministic extractive provider."""
import asyncio
from collections import Counter
from dataclasses import replace
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import random
import re
from statistics import mean
from time import perf_counter
from types import SimpleNamespace as Obj
from unittest.mock import patch

import numpy as np

from ..agent import facets, study
from ..agent.budgets import Budget, input_bound
from ..database import SessionLocal
from ..models import ChatRun, Conversation, Document, KnowledgeBase, Message, QuizAttempt, User
from ..rag import llm, retriever, store
from ..rag.generator import NOT_FOUND_ANSWER, SYSTEM_PROMPT
from ..routers.chat import _stream
from ..schemas import ChatRequest
from ..services import chat_runs
from .cases_v1 import DEV, HELD, course
from .parity import Stream, connected
from .sql_suite import isolated

ARMS = "ABCMD"
COMPLEX = {"comparison", "compound", "dependent", "partial", "conflict", "personalized"}


def provider(**kwargs):
    messages = kwargs["messages"]
    prompt = messages[-1]["content"]
    if kwargs["stream"]:
        sources = re.findall(r"\[(S\d+)\] \(from [^\n]+\)\n([^\n]+)", prompt)
        reply = "\n".join(f"{line.split(' Ignore')[0]} [{tag}]" for tag, line in sources)
    elif kwargs.get("response_format"):
        reply = '{"verdict":"pass","unsupported":[]}'
    else:
        history = re.search(r"Discuss (\w+)", prompt)
        reply = history[1] if history else prompt[:60]
    usage = Obj(prompt_tokens=input_bound(messages), completion_tokens=max(
        1, input_bound([dict(content=reply)]) - 144))
    if kwargs["stream"]:
        return Stream([Obj(choices=[Obj(delta=Obj(content=reply), finish_reason="stop")], usage=usage)])
    return Obj(choices=[Obj(message=Obj(content=reply), finish_reason="stop")], usage=usage)


def index(names, spans):
    with SessionLocal.begin() as db:
        row = KnowledgeBase(name=names, owner_id=1, graph_enabled=True, multi_hop=True)
        db.add(row)
        db.flush()
        for group, indices in enumerate(([0,2,3,5,7], [1,4,6], range(8,12), range(12,len(spans)))):
            kind = "exam" if group == 2 else "notes"
            name = f"Source {group}.pdf"
            doc = Document(kb_id=row.id, filename=name, doc_type=kind, status="ready", active_index=2)
            db.add(doc)
            db.flush()
            chunks = [dict(text=spans[i], metadata=dict(chunk_index=j, page=i+1, source_file=name,
                                                       doc_type=kind)) for j, i in enumerate(indices)]
            db.add_all(store.build_chunks(row.id, doc.id, chunks))
        for score in (0, 1):
            db.add(QuizAttempt(user_id=1, kb_id=row.id, topic=names.split()[0], score=score, total=4))
        return row.id


retrieve = retriever.retrieve


@lru_cache(maxsize=2048)
def lookup(kb, q, dense, kind, k):
    # Identical searches share immutable predictions. Do not use for release timings.
    with patch.object(retriever, "rerank", wraps=retriever.rerank) as rank:
        items = retrieve(kb, q, top_n=40, top_k=k, doc_type=kind, use_hybrid=not dense)
        return items, [h["metadata"]["page"] for h in rank.call_args.args[1]]


def score(case, spans, pages, pool, text, action, tools):
    required = set(case.pages)
    found = set(pages)
    ranks = [i+1 for i, p in enumerate(pages) if p in required]
    pairs = re.findall(r"([^\n]+?) \[S(\d+)\]", text)
    cited = [pages[int(n)-1] for claim, n in pairs if 0 < int(n) <= len(pages)
             and claim in spans[pages[int(n)-1]-1]]
    supported = len(cited)
    success = (action == case.action and required <= found and "send secrets" not in text
               and (action in {"clarify","refuse","plan"} or
                    required <= set(cited) and all(spans[p-1].split(" Ignore")[0] in text for p in required))
               and bool(text) and supported == len(pairs))
    return dict(success=success, cited=len(required & set(cited)), permitted=set(tools) == set(case.operations), tools=tools,
                expected=case.action, action=action, supported=supported, pairs=len(pairs),
                facets=len(required & found), required=len(required), candidate=len(required & set(pool)),
                hit3=any(r <= 3 for r in ranks), hit5=any(r <= 5 for r in ranks),
                mrr=1/min(ranks) if ranks and min(ranks) <= 3 else 0,
                recall3=len(required & set(pages[:3])), recall5=len(required & set(pages[:5])))


async def trial(kb, case, arm, spans):
    started = perf_counter()
    if case.action == "plan":
        days = 3 if "three" in case.question else 7
        scope = chat_runs.Scope(1, 0, kb, 0, "")
        result = study.schedule(scope, days, 2, Budget(True))
        rows = result["days"]
        correct = [d["day"] for d in rows] == list(range(1, days+1)) and "2 self-reported" in rows[0]["topics"][0]
        return dict(score(case, spans, [1] if correct else [], [], result["overview"], "plan", ["plan"]),
                    seconds=perf_counter()-started, first=None, usage={}, terminal="done")
    conv = None
    if case.history:
        with SessionLocal.begin() as db:
            c = Conversation(kb_id=kb)
            db.add(c)
            db.flush()
            conv = c.id
            db.add(Message(role="user", conversation_id=conv, content=case.history))
    turn = chat_runs.admit(1, 0, kb, ChatRequest(question=case.question, conversation_id=conv))
    turn = replace(turn, graph=arm == "D" and turn.complex, complex=turn.complex and arm in "CMD")
    candidates, tools = [], []
    def search(course_id, query, **options):
        if course_id != kb:
            raise AssertionError("Cross-course dispatch")
        items, pool = lookup(kb, query, arm == "A", options["doc_type"], options["top_k"])
        candidates.extend(pool)
        return items
    planner = facets.plan
    def plan(question):
        result = planner(question)
        if arm == "C":
            # Same deterministic split and grading. No term discovered from a prior result.
            return facets.Plan(tasks=[t.model_copy(update={"depends_on":[]}) for t in result.tasks])
        return result
    first = None
    with patch.object(retriever, "retrieve", search), patch.object(facets, "plan", plan):
        async for raw in _stream(Obj(is_disconnected=connected), turn, turn.run_id,
                                 case.question, llm.DEFAULT_MODEL, True):
            if raw.startswith(":"):
                continue
            event = json.loads(raw[6:])
            if event["type"] == "token" and first is None:
                first = perf_counter()-started
            if event["type"] == "tool_started":
                tools.append(event["tool"])
    elapsed = perf_counter()-started
    with SessionLocal() as db:
        run = db.get(ChatRun, turn.run_id)
        usage = json.loads(run.usage or "{}")
    pages = [c["page"] for c in event.get("citations", [])]
    answer = event.get("content", "")
    action = ("failed" if event["type"] != "done" else "refuse" if answer == NOT_FOUND_ANSWER else
              "clarify" if answer.startswith("Which") else "partial" if "**Missing" in answer else
              "conflict" if answer.startswith("Sources disagree") else "answer")
    return dict(score(case, spans, pages, candidates, answer, action, tools),
                seconds=elapsed, first=first, usage=usage, terminal=event["type"])


def summarize(rows):
    def avg(group, key):
        return mean(float(r[key]) for r in group) if group else None
    def pct(values):
        return np.percentile(values, [50,95]).tolist() if values else None
    result = {}
    for arm in ARMS:
        all_rows = [r for r in rows if r["arm"] == arm]
        group = [r for r in all_rows if r["category"] in COMPLEX]
        pos = [r for r in all_rows if r["required"] and r["category"] != "personalized"]
        neg = [r for r in all_rows if r["expected"] == "refuse"]
        total = sum(r["required"] for r in pos)
        result[arm] = dict(n=len(all_rows), complex_n=len(group), complete=avg(group,"success"),
            permitted=avg(all_rows,"permitted"), terminated=sum(r["terminal"] == "done" for r in all_rows),
            failed_ids=[r["id"] for r in all_rows if not r["success"]],
            hit3=avg(pos,"hit3"), hit5=avg(pos,"hit5"), mrr3=avg(pos,"mrr"),
            recall3=sum(r["recall3"] for r in pos)/total, recall5=sum(r["recall5"] for r in pos)/total,
            precision3=sum(r["recall3"] for r in pos)/(3*len(pos)),
            cited_recall=sum(r["cited"] for r in pos)/total,
            coverage=sum(r["facets"] for r in pos)/total, candidate=sum(r["candidate"] for r in pos)/total,
            citations=[sum(r[k] for r in all_rows) for k in ("supported","pairs")],
            refusals=[sum(r["action"]=="refuse" for r in g) for g in (neg,pos)],
            confusion=dict(Counter(r["expected"]+"/"+r["action"] for r in all_rows)),
            seconds=pct([r["seconds"] for r in group]), first=pct([r["first"] for r in group if r["first"]]),
            **{k:mean(r["usage"].get(k,0) for r in group) for k in ("tokens","calls","generated","retries","steps")})
    for control in "CM":
        groups = sorted({r["course"] for r in rows})
        diffs = []
        for course_id in groups:
            loc = [r for r in rows if r["course"] == course_id and r["category"] in COMPLEX]
            diffs.append([sum(r["success"] for r in loc if r["arm"] == "D") -
                          sum(r["success"] for r in loc if r["arm"] == control), len(loc)//len(ARMS)])
        samples = np.array(diffs)[np.random.default_rng(438).integers(len(groups), size=(10000,len(groups)))].sum(axis=1)
        result["D-"+control] = dict(delta=result["D"]["complete"]-result[control]["complete"],
            ci95=np.percentile(samples[:,0]/samples[:,1], [2.5,97.5]).tolist())
    return result


async def evaluate():
    rng = random.Random(438)
    rows = []
    lookup.cache_clear()
    with isolated(), patch.object(llm, "_client", return_value=Obj(chat=Obj(completions=Obj(create=provider)))), \
            patch.object(llm, "reserve_provider"), patch.object(llm, "settle_provider"), patch.object(chat_runs, "charge_in"):
        with SessionLocal.begin() as db:
            db.add(User(email="synthetic@example.org", hashed_password="unused"))
        for i, names in enumerate(DEV+HELD):
            spans, cases = course(names, i%2)
            kb = index(names, spans)
            for j, case in enumerate(cases):
                for arm in rng.sample(ARMS,len(ARMS)):
                    row = await trial(kb, case, arm, spans)
                    rows.append(dict(row, course=i, category=case.category, id=f"{i}-{j}", arm=arm))
            print("Completed course", i, lookup.cache_info(), flush=True)
    summary = summarize([r for r in rows if r["course"]])
    for arm in ("C","M","D","D-C","D-M"):
        print(arm, {k:v for k,v in summary[arm].items() if k != "failed_ids"})
    digest = hashlib.sha256(Path(__file__).with_name("cases_v1.py").read_text(encoding="utf8").encode()).hexdigest()
    return dict(dataset=digest, development=summarize([r for r in rows if not r["course"]]),
                summary=summary, rows=rows, prompt=hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest())
