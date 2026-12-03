# ADR 0001: Enforce access in the retrieval SQL, before ranking

- Status: accepted
- Date: 2026-12-03

## Context

An agent that retrieves first and filters afterwards leaks through three paths: the denied text is loaded into the process, it can influence the ranking and therefore which visible text is chosen, and a later bug in Python can expose it. Telling the model "only use HR documents" is a request, not a control.

## Decision

The predicate `tenant_id = :tenant AND allowed_groups && :groups` is part of the WHERE clause of the same query that performs the vector `ORDER BY ... LIMIT`. Each chunk carries a copy of its document's groups, so one table is filtered with one predicate.

The denied count is computed with a separate `count(*)` that selects no content.

## Consequences

- Denied rows are never selected, ranked, traced or returned. Tests assert this at the SQL level (`tests/integration/test_store_pgvector.py`) and at the API level (`tests/adversarial/test_leakage.py`).
- HNSW plus a selective WHERE can return fewer than k rows. The search transaction sets `hnsw.iterative_scan = relaxed_order` (pgvector 0.8+). A test covers this.
- The copied group column must never be updated in place. Documents are immutable here, so the copy cannot drift. A future update path must rewrite the chunks in the same transaction.
- The count reveals how many chunks in the tenant are outside the caller's groups. This is an accepted residual disclosure, documented in `security/threat-model.md`.

## Alternatives considered

- **Filter in Python after top-k.** Rejected: denied rows enter the process and can influence ranking.
- **Per-group vector indexes.** Rejected for this slice: more indexes to maintain and migrate, with little gain at learning-lab scale.
- **Row-level security policies in PostgreSQL.** Attractive for production; deferred because it needs per-request session variables and an admin role split that this slice does not model.
