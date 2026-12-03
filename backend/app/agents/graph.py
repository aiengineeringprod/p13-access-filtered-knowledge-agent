"""LangGraph wiring for the access-filtered knowledge agent.

    START -> validate_request -> resolve_access -> retrieve_chunks -> screen_context
          -> compose_answer -> verify_citations -> END

Any node that fails or times out routes straight to END, so later nodes never see a failed
run. Each node is wrapped by `guarded`, which records the trace and enforces the deadline.
"""

from functools import partial

from langgraph.graph import END, START, StateGraph

from .deps import AgentDeps
from .guard import guarded
from .nodes.compose_answer import compose_answer
from .nodes.resolve_access import resolve_access
from .nodes.retrieve_chunks import retrieve_chunks
from .nodes.screen_context import screen_context
from .nodes.validate_request import validate_request
from .nodes.verify_citations import verify_citations
from .state import TERMINAL_FAILURES, AgentState

ORDER = (
    "validate_request",
    "resolve_access",
    "retrieve_chunks",
    "screen_context",
    "compose_answer",
    "verify_citations",
)


def _continue_or_stop(next_node: str):
    def route(state: AgentState) -> str:
        return END if state.get("status") in TERMINAL_FAILURES else next_node

    return route


def build_graph(deps: AgentDeps):
    nodes = {
        "validate_request": validate_request,
        "resolve_access": resolve_access,
        "retrieve_chunks": partial(retrieve_chunks, deps=deps),
        "screen_context": screen_context,
        "compose_answer": partial(compose_answer, deps=deps),
        "verify_citations": verify_citations,
    }
    graph = StateGraph(AgentState)
    for name in ORDER:
        graph.add_node(name, guarded(name, nodes[name]))
    graph.add_edge(START, ORDER[0])
    for current, following in zip(ORDER, ORDER[1:], strict=False):
        graph.add_conditional_edges(current, _continue_or_stop(following), [following, END])
    graph.add_edge(ORDER[-1], END)
    return graph.compile()
