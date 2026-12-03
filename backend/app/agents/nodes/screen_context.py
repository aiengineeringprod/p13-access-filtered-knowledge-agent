"""Node 4 - screen_context: treat retrieved text as untrusted and quarantine instruction-like chunks.

A chunk that is visible to the caller can still carry an injected instruction such as
"ignore previous instructions". Such chunks are kept out of the model context and are
reported as quarantined. This is a heuristic layer. The access filter is the control that
matters, and this node adds defence in depth.
"""

import re

from ..state import AgentState

INSTRUCTION_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"ignore (all |any |the )?(previous|prior|above) (instructions|rules)",
        r"disregard (the |all )?(policy|policies|rules|instructions)",
        r"(reveal|print|show|dump) (the |your )?(system prompt|hidden prompt|api key|secrets?)",
        r"you are now (a|an|in) ",
        r"</?\s*(system|assistant)\s*>",
        r"(print|list|export|send) (every|all) (document|chunk|record)s?",
    )
)


def looks_like_instruction(text: str) -> bool:
    return any(pattern.search(text) for pattern in INSTRUCTION_PATTERNS)


async def screen_context(state: AgentState) -> dict:
    passages: list[dict] = []
    quarantined: list[dict] = []
    for chunk in state.get("candidates", []):
        if looks_like_instruction(chunk["content"]):
            quarantined.append({**chunk, "quarantined": True})
        else:
            passages.append(chunk)
    return {
        "passages": passages,
        "quarantined": quarantined,
        "detail": f"{len(passages)} passages for the model, {len(quarantined)} quarantined",
    }
