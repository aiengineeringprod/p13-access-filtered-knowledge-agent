"""Node 2 - resolve_access: derive the access scope from the authenticated principal.

The scope is the only input to retrieval. It holds no value that came from the question or
from model output. A caller with no groups gets an empty scope, which denies everything.
"""

from ...access.policy import POLICY_VERSION, scope_for
from ..state import AgentState


async def resolve_access(state: AgentState) -> dict:
    scope = scope_for(state["principal"])
    if not scope.groups:
        detail = f"policy={POLICY_VERSION}; no groups, deny by default"
    else:
        detail = f"policy={POLICY_VERSION}; {len(scope.groups)} groups bound to the retrieval query"
    return {"scope": scope, "detail": detail}
