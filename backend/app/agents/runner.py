"""Runs the graph under a whole-run deadline and persists the result with its audit event.

Idempotency: a run is keyed by (tenant, caller, Idempotency-Key). Replaying the same key and
request returns the stored run with created=False. Reusing the key for a different request is
a conflict. If the COMMIT outcome is unknown, the client retries with the same key, and the
stored row (if the commit landed) is returned instead of a second run.
"""

import asyncio
import time
from datetime import UTC, datetime
from uuid import uuid4

from ..access.policy import POLICY_VERSION, scope_for
from ..contracts import DomainError, Principal
from ..ingestion.store import CommitOutcomeUnknown, DatabaseUnavailable, VectorStore
from ..limits import RunLimiter
from ..telemetry import agent_runs, denied_chunks
from .graph import build_graph
from .state import AgentState

PREVIEW_CHARS = 160


def preview(text: str) -> str:
    return text if len(text) <= PREVIEW_CHARS else text[:PREVIEW_CHARS] + "..."


class AgentRunner:
    def __init__(self, *, graph, store: VectorStore, limiter: RunLimiter) -> None:
        self.graph = graph
        self.store = store
        self.limiter = limiter

    async def run(self, *, principal: Principal, body, idempotency_key: str, request_id: str) -> tuple[dict, bool]:
        existing = await self.store.get_run_by_key(principal.tenant_id, principal.caller_id, idempotency_key)
        if existing is not None:
            if existing["question"] != body.question or existing["purpose"] != body.purpose:
                raise DomainError(409, "CONFLICT", "Idempotency-Key was already used for a different request")
            return to_view(existing), False

        self.limiter.check(principal.caller_id)
        run_id = uuid4()
        started = time.perf_counter()
        budget = body.deadline_ms / 1000
        state: AgentState = {
            "run_id": str(run_id),
            "principal": principal,
            "purpose": body.purpose,
            "question": body.question,
            "top_k": body.top_k,
            "deadline_at": time.monotonic() + budget,
            "status": "running",
            "trace": [],
        }
        try:
            final = await asyncio.wait_for(self.graph.ainvoke(state), timeout=budget + 0.5)
        except TimeoutError:
            final = {**state, "status": "timed_out", "error_code": "DEADLINE_EXCEEDED", "trace": []}
        except Exception as exc:  # noqa: BLE001 - recorded by type only; the run is still persisted
            final = {
                **state,
                "status": "failed",
                "error_code": "INTERNAL_FAILURE",
                "trace": [{"node": "graph", "status": "failed", "duration_ms": 0, "detail": type(exc).__name__}],
            }

        status = final.get("status")
        if status in (None, "running"):
            status = "failed"
        error_code = final.get("error_code") if status in ("failed", "timed_out") else None
        if status == "failed" and error_code is None:
            error_code = "NODE_FAILED"
        scope = final.get("scope") or scope_for(principal)
        quarantined_ids = {chunk["chunk_id"] for chunk in final.get("quarantined", [])}
        retrieved = [
            {
                "chunk_id": chunk["chunk_id"],
                "document_id": chunk["document_id"],
                "filename": chunk["filename"],
                "chunk_index": chunk["chunk_index"],
                "score": chunk["score"],
                "preview": preview(chunk["content"]),
                "quarantined": chunk["chunk_id"] in quarantined_ids,
            }
            for chunk in final.get("candidates", [])
        ]
        created_at = datetime.now(UTC)
        row = {
            "id": run_id,
            "tenant": principal.tenant_id,
            "caller": principal.caller_id,
            "key": idempotency_key,
            "purpose": body.purpose,
            "question": body.question,
            "status": status,
            "error_code": error_code,
            "answer": final.get("answer") or "",
            "policy": POLICY_VERSION,
            "groups": scope.group_list,
            "denied": int(final.get("denied_count", 0)),
            "visible": len(final.get("candidates", [])),
            "quarantined": len(quarantined_ids),
            "retrieved": retrieved,
            "citations": final.get("citations", []),
            "trace": final.get("trace", []),
            "latency": round((time.perf_counter() - started) * 1000),
            "request_id": request_id,
            "created": created_at,
        }
        audit = {
            "tenant": principal.tenant_id,
            "caller": principal.caller_id,
            "action": "agent_run",
            "resource": f"agent_run/{run_id}",
            "outcome": status,
            "policy": POLICY_VERSION,
            "request_id": request_id,
            "created": created_at,
        }
        try:
            saved, created = await self.store.save_run(row, audit)
        except CommitOutcomeUnknown as exc:
            raise DomainError(
                503, "UNKNOWN_OUTCOME", "Run commit outcome unknown. Retry with the same Idempotency-Key."
            ) from exc
        except DatabaseUnavailable as exc:
            raise DomainError(503, "STORE_UNAVAILABLE", "Run store is unavailable; nothing was saved") from exc
        agent_runs.labels(status=status).inc()
        denied_chunks.observe(row["denied"])
        return to_view(saved), created


def to_view(row: dict) -> dict:
    """Shape a stored run as the AgentRunView contract. Works for fresh and replayed runs."""
    return {
        "run_id": row["id"],
        "status": row["status"],
        "error_code": row["error_code"],
        "purpose": row["purpose"],
        "question": row["question"],
        "answer": row["answer"],
        "access": {
            "policy_version": row["policy_version"],
            "tenant_id": row["tenant_id"],
            "caller_id": row["caller_id"],
            "groups": row["groups"],
            "enforced_in": "sql_where_clause",
            "denied_chunk_count": row["denied_chunk_count"],
            "visible_candidates": row["visible_candidates"],
        },
        "retrieved": row["retrieved"],
        "citations": row["citations"],
        "quarantined_count": row["quarantined_count"],
        "trace": row["trace"],
        "latency_ms": row["latency_ms"],
        "request_id": row["request_id"],
        "created_at": row["created_at"],
    }


def build_runner(deps, store: VectorStore, limiter: RunLimiter) -> AgentRunner:
    return AgentRunner(graph=build_graph(deps), store=store, limiter=limiter)
