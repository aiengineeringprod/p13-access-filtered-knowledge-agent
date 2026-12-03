"""Access policy: deny by default, decided from the authenticated principal only.

Two enforcement points use these rules:

1. The retrieval query. The SQL WHERE clause (ingestion/store.py) applies
   `tenant_id = :tenant AND allowed_groups && :groups` BEFORE the vector ORDER BY,
   so a denied chunk is never read into the agent, never ranked and never returned.
2. The post-answer check (agents/nodes/verify_citations.py). Every cited chunk must
   still satisfy the same predicate, as an independent postcondition.

The functions below are the Python form of the same predicate. Parity tests keep the
two in step (tests/unit/test_policy.py).
"""

from dataclasses import dataclass

from ..contracts import Principal

POLICY_VERSION = "access-policy/2026-12-01"
WRITE_ROLES = frozenset({"contributor", "steward"})
DELETE_ROLES = frozenset({"steward"})


@dataclass(frozen=True)
class AccessScope:
    """Identity and groups for one request. Built from the API key, never from the model or the body."""

    tenant_id: str
    caller_id: str
    role: str
    groups: tuple[str, ...]

    @property
    def group_list(self) -> list[str]:
        return list(self.groups)


def scope_for(principal: Principal) -> AccessScope:
    return AccessScope(
        tenant_id=principal.tenant_id,
        caller_id=principal.caller_id,
        role=principal.role,
        groups=tuple(sorted(set(principal.groups))),
    )


def may_read(scope: AccessScope, allowed_groups: list[str] | tuple[str, ...]) -> bool:
    """A document is readable when the caller shares at least one group with it. Empty means nobody."""
    return any(group in scope.groups for group in allowed_groups)


def may_assign(scope: AccessScope, groups: list[str]) -> bool:
    """Least privilege: a caller can only grant groups it holds itself, and must grant at least one."""
    return bool(groups) and set(groups) <= set(scope.groups)


def may_write(scope: AccessScope) -> bool:
    return scope.role in WRITE_ROLES


def may_delete(scope: AccessScope) -> bool:
    return scope.role in DELETE_ROLES
