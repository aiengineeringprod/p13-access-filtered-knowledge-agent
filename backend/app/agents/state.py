"""Shared LangGraph state. Each node returns only the keys it owns; `trace` is appended by the guard."""

import operator
from typing import Annotated, TypedDict

from ..access.policy import AccessScope
from ..contracts import Principal

TERMINAL_FAILURES = frozenset({"failed", "timed_out"})


class AgentState(TypedDict, total=False):
    run_id: str
    principal: Principal
    purpose: str
    question: str
    top_k: int
    deadline_at: float  # time.monotonic() value; the whole run must finish before it
    scope: AccessScope  # written by resolve_access; the only input to retrieval
    candidates: list[dict]  # visible chunks, best first, as returned by the filtered query
    denied_count: int  # counted in SQL; the denied content itself is never loaded
    passages: list[dict]  # candidates that passed screening
    quarantined: list[dict]  # visible but instruction-like; never placed in the model context
    answer: str
    citations: list[dict]
    status: str  # running | answered | insufficient_evidence | failed | timed_out
    error_code: str | None
    trace: Annotated[list[dict], operator.add]
