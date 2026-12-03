# ADR 0002: Deny-by-default flat groups with least-privilege grants

- Status: accepted
- Date: 2026-12-03

## Context

The PRD asks for authorization at the final enforcement point, deny by default, and tenant isolation. Full ABAC or relationship-based authorization would dominate a single vertical slice.

## Decision

- Identity is a key that maps to `tenant_id`, `caller_id`, `role` (reader, contributor, steward) and a sorted set of `groups`.
- A document is readable when the caller shares at least one group with it. A document must carry at least one group (`CHECK cardinality BETWEEN 1 AND 8`).
- A caller with no groups reads nothing. The code returns before querying.
- Writers (contributor, steward) can only grant groups they hold. `GROUP_NOT_HELD` (403) otherwise.
- Deletion requires the steward role and visibility.
- Group names are lowercase and checked by pattern. They are compared exactly, with no prefix or case folding.
- Identical content with different groups is `ACL_CONFLICT` (409), so a re-upload cannot silently change who can read it.

## Consequences

- Simple to reason about, test exhaustively and explain. Parity between the Python predicate and the SQL predicate is tested.
- No inheritance, no nested groups, no per-document user grants, no expiry. These are listed as deferred.
- Group membership is trusted from the key configuration. In production it would come from the identity provider, with its own review.

## Alternatives considered

- **Role-only access.** Rejected: an HR reader and a finance reader would have identical rights.
- **Per-document ACL lists of users.** Rejected for this slice: they do not scale and are hard to review.
