"""Direct and LangGraph dispatch share exactly the same guarded transitions."""
import asyncio
import logging
from dataclasses import replace
from functools import lru_cache

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context

from ..config import settings
from ..rag import byok
from ..services.chat_runs import authorize
from . import facets
from .budgets import Exhausted
from .nodes import Context, NODES, rewrite_fallback
from .state import State


async def invoke(name: str, context: Context) -> State:
    budget = context.budget
    budget.take("steps")
    budget.take("nodes")
    if name == "verify":
        context.event("verifying", attempt=budget.used["checks"] + 1)
    elif name == "revise":
        context.event("revision", stage="rechecking")
    elif name in {"plan", "rewrite", "draft", "talk"}:
        context.event("status", stage={"plan": "planning", "rewrite": "refining"}.get(name, "writing"))
    elif name in {"search", "exam"} and not context.plan:
        tool = context.task.operation if name == "search" else "search_exam_papers"
        if name == "search" or context.task.operation == "retrieve_evidence":
            context.event("tool_started", tool=tool, task_id=name)
    # Only a streamed draft holds tokens for its check. A revision is never shown
    # before its recheck, so a recheck that cannot run leaves it unverified.
    check = settings.self_check and name == "draft" and bool(context.hits)
    if context.saver:
        await asyncio.to_thread(context.saver.debit)
    if name == "facet":
        task = facets.pending(context)
        has_query = bool(facets.resolve(task, context.results))
        if has_query:
            context.event("tool_started", tool=task.operation, task_id=task.id)
        # A cancelled native call may return later. Only adopt a timely result.
        worker = replace(context, results=dict(context.results))
        try:
            with budget.stage(name) as seconds:
                async with asyncio.timeout(seconds):
                    update = await asyncio.to_thread(NODES[name], worker)
            context.results = worker.results
        except (TimeoutError, Exhausted) as exc:
            budget.remaining()
            if isinstance(exc, Exhausted) and str(exc) not in {"stage timeout", "CPU capacity"}:
                raise
            context.results.setdefault(task.id, [])
            update = dict(next_node="merge")
        if has_query:
            context.event("tool_completed", task_id=task.id, tool=task.operation,
                          count=len(context.results[task.id]))
    else:
        # Optional calls may finish after their time limit. Adopt their
        # changes only after they return within the stage deadline.
        # The related-exam lookup only adds links to a finished answer, so a busy
        # CPU slot or its own stage timeout must not discard that answer.
        optional = name in {"rewrite", "verify", "revise", "exam"}
        worker = replace(context) if optional else context
        try:
            with budget.stage(name, checking=check) as seconds:
                async with asyncio.timeout(seconds):
                    if name in {"route", "grade", "validate", "safe", "merge", "plan"}:
                        update = NODES[name](worker)
                    else:
                        if name not in {"search", "exam"}:  # search authorizes after acquiring the CPU slot
                            await asyncio.to_thread(authorize, context.turn)
                        budget.remaining()
                        update = await asyncio.to_thread(NODES[name], worker)
            if name == "rewrite":
                context.query = worker.query
            elif name == "verify":
                context.verification = worker.verification
            elif name == "revise":
                context.answer, context.replaced = worker.answer, worker.replaced
                context.truncated = worker.truncated
            elif name == "exam":
                context.links, context.answer = worker.links, worker.answer
                context.replaced, context.verification = worker.replaced, worker.verification
        except (TimeoutError, Exhausted) as exc:
            logging.getLogger(__name__).warning("Chat stage stopped stage=%s reason=%s", name, type(exc).__name__)
            # Cancellation and the turn deadline still raise ("cancelled or timed out").
            skippable = ({"stage timeout", "CPU capacity", "tools", "searches"} if name == "exam"
                         else {"stage timeout"})
            if not optional or (isinstance(exc, Exhausted) and str(exc) not in skippable):
                raise
            budget.remaining()
            if name == "rewrite":
                update = rewrite_fallback(context)
            elif name == "verify":
                context.verification = dict(verdict="unavailable", unsupported=[],
                                            revised=context.replaced, rechecked=False)
                update = dict(next_node="safe" if context.plan else "ready", verdict="unavailable")
            elif name == "exam":
                context.links = []  # Publish the checked answer without related exam links.
                update = dict(next_node="ready")
            else:
                update = dict(next_node="safe")
    if name in {"search", "exam"} and not context.plan:
        if name == "search" or context.task.operation == "retrieve_evidence":
            context.event("tool_completed", tool=tool, task_id=name,
                          count=len(context.hits if name == "search" else context.links))
    if name in {"grade", "merge"} and update["next_node"] in {"draft", "validate", "safe"}:
        context.event("evidence_ready", source_count=len(context.hits), partial=bool(context.missing))
    return {**update, "usage": dict(budget.used),
            "status": "ready" if update["next_node"] == "ready" else "running"}


def _node(name):
    async def step(state: State, runtime: Runtime[Context]):
        if state["next_node"] != name or state["scope"] != runtime.context.turn.scope:
            raise ValueError("Unexpected transition")
        context = runtime.context
        update = await invoke(name, context)
        if context.saver:
            await asyncio.to_thread(context.saver.save, name, update)
        return update
    return step


@lru_cache
def compiled():
    graph = StateGraph(State, context_schema=Context)
    graph.add_conditional_edges(START, lambda state: state["next_node"], {n: n for n in NODES})
    for name in NODES:
        graph.add_node(name, _node(name))
        graph.add_conditional_edges(name, lambda state: state["next_node"],
                                    {**{n: n for n in NODES}, "ready": END})
    return graph.compile()


async def execute(context: Context):
    # This task's context, copied into every to_thread call, carries the key.
    with byok.using(context.llm):
        return await _execute(context)


async def _execute(context: Context):
    turn = context.turn
    state = State(schema_version=1, scope=turn.scope, run_id=turn.run_id, status="running",
                  history_ids=[m.id for m in turn.history], next_node="route")
    if context.saver:
        state.update(next_node=context.saver.data["next"], route="retrieval")
        if state["next_node"] == "ready":
            return {**state, "status": "ready"}
    if turn.graph:
        with tracing_context(enabled=False):
            state = await compiled().ainvoke(state, context=context,
                                             config={"recursion_limit": context.budget.limits["steps"]})
    else:
        while state["next_node"] != "ready":
            state.update(await invoke(state["next_node"], context))
    if state["status"] != "ready":
        raise ValueError("Incomplete run")
    return state
