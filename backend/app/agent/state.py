"""Only opaque references and bounded control data enter LangGraph."""
from typing import Literal, TypedDict

from ..services.chat_runs import Scope


class State(TypedDict, total=False):
    schema_version: int
    scope: Scope
    run_id: str
    history_ids: list[int]
    route: Literal["conversational", "retrieval"]
    next_node: str
    evidence: list[tuple[int, str, int, int, int]]
    usage: dict[str, int]
    verdict: Literal["pass", "fail", "unavailable"]
    status: Literal["running", "ready"]
