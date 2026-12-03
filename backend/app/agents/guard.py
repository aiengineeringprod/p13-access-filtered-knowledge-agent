"""Node guard: the run deadline, error mapping and one trace event per node.

Every node runs through `guarded`. It checks the remaining run budget before starting,
bounds the node with the same deadline, converts known failures to stable codes, and
records name, status, duration and a detail string with counts only. Unexpected errors
are reported by type. Their messages are not returned, because they can contain content.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

from ..contracts import PipelineFailure
from ..telemetry import node_seconds, tracer
from .state import TERMINAL_FAILURES, AgentState

logger = logging.getLogger("p13.agent")
NodeFn = Callable[[AgentState], Awaitable[dict]]


def guarded(name: str, node: NodeFn) -> NodeFn:
    async def run(state: AgentState) -> dict:
        started = time.perf_counter()
        remaining = state["deadline_at"] - time.monotonic()
        if remaining <= 0:
            return _event(name, "timed_out", "DEADLINE_EXCEEDED", 0, "deadline reached before the node started")
        with tracer.start_as_current_span(f"agent.node.{name}") as span:
            try:
                update = dict(await asyncio.wait_for(node(state), timeout=remaining))
            except TimeoutError:
                return _event(name, "timed_out", "DEADLINE_EXCEEDED", _ms(started), "node exceeded the run deadline")
            except PipelineFailure as failure:
                code = failure.code
                status = "timed_out" if failure.status == "timed_out" else "failed"
                span.set_attribute("error.code", code)
                return _event(name, status, code, _ms(started), failure.message)
            except Exception as exc:  # noqa: BLE001 - converted to a stable code; content is not logged
                logger.error("node_failed node=%s type=%s", name, type(exc).__name__)
                span.set_attribute("error.type", type(exc).__name__)
                return _event(name, "failed", "INTERNAL_FAILURE", _ms(started), "internal error; see server logs")
        duration = _ms(started)
        node_seconds.labels(node=name).observe(duration / 1000)
        detail = str(update.pop("detail", ""))
        status = "failed" if update.get("status") in TERMINAL_FAILURES else "completed"
        update["trace"] = [{"node": name, "status": status, "duration_ms": duration, "detail": detail}]
        if status == "failed":
            update.setdefault("error_code", "NODE_FAILED")
        return update

    run.__name__ = f"guarded_{name}"
    return run


def _event(name: str, status: str, code: str, duration: int, detail: str) -> dict:
    return {
        "status": status,
        "error_code": code,
        "trace": [{"node": name, "status": status, "duration_ms": duration, "detail": f"{code}: {detail}"}],
    }


def _ms(started: float) -> int:
    return max(0, round((time.perf_counter() - started) * 1000))
