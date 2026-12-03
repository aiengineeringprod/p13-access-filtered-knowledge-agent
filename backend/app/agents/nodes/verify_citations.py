"""Node 6 - verify_citations: the final postcondition, checked outside the model.

1. Every passage the answer could cite must still satisfy the access predicate for this
   scope. A violation fails the run with ACCESS_POSTCONDITION_FAILED. It is never silently fixed.
2. Citation markers that do not map to a passage are removed, so the model cannot invent a source.
3. An answer with no valid citation is downgraded to insufficient_evidence.
"""

import re

from ...access.policy import may_read
from ...contracts import PipelineFailure, RunStatus
from ..state import AgentState

MARKER = re.compile(r"\[(\d{1,2})\]")
NO_EVIDENCE = "The documents you can access do not contain enough evidence to answer this question."


async def verify_citations(state: AgentState) -> dict:
    scope = state["scope"]
    passages = state.get("passages", [])
    for passage in passages:
        if not may_read(scope, passage["allowed_groups"]):
            raise PipelineFailure("ACCESS_POSTCONDITION_FAILED", "A passage failed the access re-check; run refused")

    answer = state.get("answer", "")
    valid = set(range(1, len(passages) + 1))

    def keep(match: re.Match) -> str:
        return match.group(0) if int(match.group(1)) in valid else ""

    cleaned = MARKER.sub(keep, answer).strip()
    markers = sorted({int(m) for m in MARKER.findall(cleaned)})
    if not cleaned or not markers:
        return {
            "status": RunStatus.INSUFFICIENT_EVIDENCE.value,
            "answer": NO_EVIDENCE,
            "citations": [],
            "detail": "no valid citation in the answer",
        }
    citations = [
        {
            "marker": marker,
            "chunk_id": passages[marker - 1]["chunk_id"],
            "document_id": passages[marker - 1]["document_id"],
            "filename": passages[marker - 1]["filename"],
        }
        for marker in markers
    ]
    return {
        "status": RunStatus.ANSWERED.value,
        "answer": cleaned,
        "citations": citations,
        "detail": f"{len(citations)} citations, all re-checked against the scope",
    }
