"""Node 5 - compose_answer: ask the model for an answer over the screened passages only.

The model receives passages numbered 1..n and must cite by number. It never receives a
chunk that was denied, quarantined, or retrieved for another tenant, because none of those
reach `passages`.
"""

from ..deps import AgentDeps
from ..state import AgentState


async def compose_answer(state: AgentState, *, deps: AgentDeps) -> dict:
    passages = state.get("passages", [])
    if not passages:
        return {"answer": "", "detail": "no passages to answer from; model not called"}
    model_input = [{"text": passage["content"]} for passage in passages]
    answer = await deps.answer_model.answer(state["question"], model_input)
    return {"answer": answer.strip(), "detail": f"model={deps.answer_model.name} passages={len(passages)}"}
