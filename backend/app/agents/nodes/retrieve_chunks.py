"""Node 3 - retrieve_chunks: call the search tool with the access scope.

Access is enforced inside the tool's SQL. This node only records the result, which holds
visible chunks and a count of denied chunks. Chunk text stays in state for the model, and
the API returns only short previews.
"""

from ...tools.search_chunks import search_chunks
from ..deps import AgentDeps
from ..state import AgentState


async def retrieve_chunks(state: AgentState, *, deps: AgentDeps) -> dict:
    scope = state["scope"]
    result = await search_chunks(deps.store, deps.embedder, scope, state["question"], state["top_k"])
    candidates = [
        {
            "chunk_id": hit["chunk_id"],
            "document_id": hit["document_id"],
            "filename": hit["filename"],
            "chunk_index": hit["chunk_index"],
            "score": round(float(hit["score"]), 4),
            "content": hit["content"],
            "allowed_groups": hit["allowed_groups"],
            "quarantined": False,
        }
        for hit in result.hits
    ]
    return {
        "candidates": candidates,
        "denied_count": result.denied_count,
        "detail": f"visible={len(candidates)} denied_count={result.denied_count} enforced_in={result.enforced_in}",
    }
