"""Node 1 - validate_request: reject malformed questions before any retrieval or model call.

Identity is not checked here. The API already bound the tenant and caller to the credential.
"""

import re

from ...contracts import PipelineFailure
from ..state import AgentState

CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


async def validate_request(state: AgentState) -> dict:
    question = state.get("question", "")
    if not question.strip():
        raise PipelineFailure("QUESTION_INVALID", "Question is empty")
    if CONTROL_CHARACTERS.search(question):
        raise PipelineFailure("QUESTION_INVALID", "Control characters are not allowed in the question")
    return {"detail": f"question of {len(question)} characters; identity bound from credential"}
