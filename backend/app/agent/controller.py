"""The chat turn controller: a bounded loop over the steps in nodes.py.

Each step returns the name of the next one. Code, not the model, picks it, and
every step runs inside its stage budget.
"""
import asyncio
import logging
from dataclasses import replace

from ..config import settings
from ..rag import byok
from ..services.chat_runs import authorize
from .budgets import Exhausted
from .nodes import Context, NODES, rewrite_fallback


async def invoke(name: str, context: Context) -> dict:
    budget = context.budget
    budget.take("steps")
    budget.take("nodes")
    if name == "verify":
        context.event("verifying", attempt=budget.used["checks"] + 1)
    elif name == "revise":
        context.event("revision", stage="rechecking")
    elif name in {"rewrite", "draft", "talk"}:
        context.event("status", stage="refining" if name == "rewrite" else "writing")
    elif name in {"search", "exam"}:
        tool = context.task.operation if name == "search" else "search_exam_papers"
        if name == "search" or context.task.operation == "retrieve_evidence":
            context.event("tool_started", tool=tool, task_id=name)
    # Only a streamed draft holds tokens for its check. A revision is never shown
    # before its recheck, so a recheck that cannot run leaves it unverified.
    check = settings.self_check and name == "draft" and bool(context.hits)
    # Optional calls may finish after their time limit. Adopt their changes only
    # after they return within the stage deadline. The related-exam lookup only
    # adds links to a finished answer, so a busy CPU slot or its own stage
    # timeout must not discard that answer.
    optional = name in {"rewrite", "verify", "revise", "exam"}
    worker = replace(context) if optional else context
    try:
        with budget.stage(name, checking=check) as seconds:
            async with asyncio.timeout(seconds):
                if name in {"route", "grade", "validate", "safe"}:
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
            context.links = worker.links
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
            update = dict(next_node="ready", verdict="unavailable")
        elif name == "exam":
            context.links = []  # Publish the checked answer without related exam links.
            update = dict(next_node="ready")
        else:
            update = dict(next_node="safe")
    if name in {"search", "exam"}:
        if name == "search" or context.task.operation == "retrieve_evidence":
            context.event("tool_completed", tool=tool, task_id=name,
                          count=len(context.hits if name == "search" else context.links))
    if name == "grade" and update["next_node"] in {"draft", "validate", "safe"}:
        context.event("evidence_ready", source_count=len(context.hits), partial=False)
    return {**update, "usage": dict(budget.used),
            "status": "ready" if update["next_node"] == "ready" else "running"}


async def execute(context: Context) -> dict:
    # This task's context, copied into every to_thread call, carries the key.
    with byok.using(context.llm):
        state = dict(next_node="route", status="running")
        while state["next_node"] != "ready":
            state.update(await invoke(state["next_node"], context))
        if state["status"] != "ready":
            raise ValueError("Incomplete run")
        return state
