# Architecture

## Components

| Component | Responsibility | Where |
| --- | --- | --- |
| UI (React, nginx in Compose) | Connect with a key, run the agent, show the access filter, trace and citations | `frontend/`, `compose.yaml` service `ui` |
| API (FastAPI) | Authenticate, check identity and roles, route, map errors to codes | `backend/app/main.py` |
| Access policy | Scope from the principal; deny by default; least-privilege grants | `backend/app/access/policy.py` |
| Ingestion pipeline | Load → chunk → embed → store, idempotent by content hash | `backend/app/ingestion/` |
| Store | Every read and write carries tenant and groups in SQL | `backend/app/ingestion/store.py` |
| Search tool | The only retrieval route for the agent | `backend/app/tools/search_chunks.py` |
| Agent graph | Six nodes under a guard, deadline and trace | `backend/app/agents/` |
| Model adapters | Fixture or Azure embeddings and chat, behind protocols | `backend/app/providers.py`, `ingestion/embed.py` |
| PostgreSQL + pgvector | Documents, chunks with `vector(384)`, runs, audit | `backend/app/db.py`, `deploy/init.sql` |
| Tracing (Jaeger) | Receives OpenTelemetry spans from the API | `compose.yaml` service `tracing` |

## Request flow for an agent run

```mermaid
sequenceDiagram
  participant C as Caller
  participant A as API
  participant G as LangGraph
  participant S as Store (SQL)
  C->>A: POST /api/v1/agent/runs (X-API-Key, Idempotency-Key)
  A->>A: authenticate; body tenant/caller must match key
  A->>S: replay check by (tenant, caller, key)
  A->>G: run with scope from key, deadline_ms
  G->>G: validate_request
  G->>G: resolve_access (groups from key only)
  G->>S: search_visible(tenant, groups) and count_denied(tenant, groups)
  S-->>G: visible hits, denied count (no denied rows)
  G->>G: screen_context (quarantine instruction-like text)
  G->>G: compose_answer (model sees passages only)
  G->>G: verify_citations (re-check every cited passage)
  G-->>A: status, answer, citations, trace
  A->>S: save run + audit event in one transaction
  A-->>C: 201 AgentRunView (or 200 on replay)
```

Every node runs through `guarded`: it refuses to start past the run deadline, converts failures to stable codes, and appends one trace event with counts only.

## Graph

```text
START -> validate_request -> resolve_access -> retrieve_chunks -> screen_context
      -> compose_answer -> verify_citations -> END
```

Each edge is conditional. If the node that just ran set `status` to `failed` or `timed_out`, the edge goes to END. Downstream nodes never see a failed run, and the model is not called when retrieval fails.

| Node file | Input from state | Output to state | Failure codes |
| --- | --- | --- | --- |
| `nodes/validate_request.py` | question | detail (counts only) | `QUESTION_INVALID` |
| `nodes/resolve_access.py` | principal | `scope` | none (empty groups → deny by default) |
| `nodes/retrieve_chunks.py` | scope, question, top_k | `candidates`, `denied_count` | `DEPENDENCY_TIMEOUT`, `DEADLINE_EXCEEDED` |
| `nodes/screen_context.py` | candidates | `passages`, `quarantined` | none |
| `nodes/compose_answer.py` | passages, question | `answer` | `DEPENDENCY_UNAVAILABLE` |
| `nodes/verify_citations.py` | passages, answer, scope | `answer`, `citations`, `status` | `ACCESS_POSTCONDITION_FAILED` |

The tool `tools/search_chunks.py` is called by `retrieve_chunks`. It takes an `AccessScope`, never a tenant or group list from the model.

## Data model

```text
documents_v1  (id, tenant_id, caller_id, filename, content_hash, allowed_groups text[], chunk_count, ...)
              UNIQUE (tenant_id, content_hash)  CHECK cardinality(allowed_groups) BETWEEN 1 AND 8
chunks_v1     (id, document_id -> documents_v1, tenant_id, allowed_groups text[] (copy), chunk_index,
               content, embedding vector(384), ...)
              UNIQUE (document_id, chunk_index)
              INDEX chunks_tenant_idx (tenant_id); GIN chunks_groups_gin (allowed_groups);
              HNSW chunks_embedding_hnsw (embedding vector_cosine_ops)
agent_runs_v1 (id, tenant_id, caller_id, idempotency_key, purpose, question, status, error_code, answer,
               policy_version, groups text[], denied_chunk_count, visible_candidates, quarantined_count,
               retrieved jsonb, citations jsonb, trace jsonb, latency_ms, request_id, created_at)
              UNIQUE (tenant_id, caller_id, idempotency_key)
audit_events_v1 (id, tenant_id, caller_id, action, resource, outcome, policy_version, request_id, created_at)
```

`allowed_groups` is copied onto each chunk so the retrieval query filters a single table with one predicate. Documents are never updated in place, so the copy cannot drift.

## Enforcement points

1. **Retrieval query** (`store.search_visible`): `WHERE c.tenant_id = :tenant AND c.allowed_groups && :groups ORDER BY embedding <=> :query LIMIT :k`. Denied rows are never selected, ranked or returned to Python.
2. **Count** (`store.count_denied`): `count(*) WHERE tenant AND NOT (allowed_groups && :groups)`. Count only; no denied row is read.
3. **Read and delete** (`get_visible`, `delete_visible`, `list_visible`): the same predicate. A non-visible document is indistinguishable from a missing one.
4. **Postcondition** (`verify_citations`): every passage that could be cited is re-checked in Python against the scope. A failure fails the run.
5. **Ingestion grant** (`policy.may_assign`): a writer can label a document only with groups it holds.

Vector search sets `hnsw.iterative_scan = relaxed_order` in its transaction. Without it, an HNSW scan that is followed by a selective filter can return fewer than k rows. A test in `tests/integration/test_store_pgvector.py` covers this case.

## Failure and retry behaviour

| Situation | Behaviour | Code |
| --- | --- | --- |
| Embedding endpoint times out | Bounded retries (Azure adapter, transient statuses only), then the stage deadline | `DEPENDENCY_TIMEOUT` (run failed, or 504 on search) |
| Run exceeds `deadline_ms` | The guard refuses the next node; the run ends `timed_out` | `DEADLINE_EXCEEDED` |
| Commit sent, result lost | The client retries with the same key or content; the unique constraint reconciles | `UNKNOWN_OUTCOME` (503) |
| Same run key, different request | Refused | `CONFLICT` (409) |
| Caller over quota | Refused before any work | `RATE_LIMITED` (429) |
| Failure before commit | Transaction rolled back; no partial document or run | `STORE_UNAVAILABLE` (503) |

## Observability

- One OpenTelemetry span per node (`agent.node.<name>`), exported over OTLP/HTTP when `OTEL_EXPORTER_OTLP_ENDPOINT` is set.
- Prometheus counters and histograms: `p13_agent_runs{status}`, `p13_agent_node_seconds{node}`, `p13_access_denied_chunks`, `p13_access_denials{code}`. Served at `/metrics` to stewards.
- Audit events in `audit_events_v1`, readable by stewards at `/api/v1/audit`.
- No span, metric label, trace event or audit row contains document text, question text, or the denied content.

## Configuration

Keys are read from `AUTH_KEYS` (JSON mapping a random 32+ character key to tenant, caller, role and groups). `MODEL_PROVIDER` is `fixture` by default. `azure` requires the endpoint, an embedding deployment and a chat deployment. `RUNS_PER_MINUTE` sets the per-caller run quota (default 30).
