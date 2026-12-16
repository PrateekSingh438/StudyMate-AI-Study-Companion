"""Direct and LangGraph dispatch share exactly the same guarded transitions."""
import asyncio
from functools import lru_cache

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context

from ..config import settings
from ..services.chat_runs import authorize
from .nodes import Context, NODES
from .state import State


async def invoke(name: str, context: Context) -> State:
    budget = context.budget
    budget.take("steps")
    budget.take("nodes")
    check = settings.self_check and name in {"draft", "revise"} and bool(context.hits)
    with budget.stage(name, checking=check) as seconds:
        async with asyncio.timeout(seconds):
            if name in {"route", "grade", "validate", "safe"}:
                update = NODES[name](context)
            else:
                if name not in {"search", "exam"}:  # search authorizes after acquiring the CPU slot
                    await asyncio.to_thread(authorize, context.turn)
                budget.remaining()
                update = await asyncio.to_thread(NODES[name], context)
    return {**update, "usage": dict(budget.used),
            "status": "ready" if update["next_node"] == "ready" else "running"}


def _node(name):
    async def step(state: State, runtime: Runtime[Context]):
        if state["next_node"] != name or state["scope"] != runtime.context.turn.scope:
            raise ValueError("Unexpected transition")
        return await invoke(name, runtime.context)
    return step


@lru_cache
def compiled():
    graph = StateGraph(State, context_schema=Context)
    graph.add_edge(START, "route")
    for name in NODES:
        graph.add_node(name, _node(name))
        graph.add_conditional_edges(name, lambda state: state["next_node"],
                                    {**{n: n for n in NODES}, "ready": END})
    return graph.compile()


async def execute(context: Context):
    turn = context.turn
    state = State(schema_version=1, scope=turn.scope, run_id=turn.run_id, status="running",
                  history_ids=[m.id for m in turn.history], next_node="route")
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
