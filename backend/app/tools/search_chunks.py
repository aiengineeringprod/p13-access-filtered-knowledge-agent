"""Tool: search_chunks. The only route from the agent to stored content.

Input is the query text and an AccessScope. The tool never accepts a tenant or group list
from the model. The scope comes from the authenticated principal and is passed straight
into the store's query. The result carries a denied count and visible hits only.
"""

from dataclasses import dataclass

from ..access.policy import AccessScope
from ..ingestion.embed import Embedder
from ..ingestion.store import VectorStore


@dataclass(frozen=True)
class RetrievalResult:
    hits: list[dict]
    denied_count: int
    enforced_in: str = "sql_where_clause"


async def search_chunks(
    store: VectorStore, embedder: Embedder, scope: AccessScope, query: str, top_k: int
) -> RetrievalResult:
    vector = (await embedder.embed([query]))[0]
    hits = await store.search_visible(scope.tenant_id, scope.group_list, vector, top_k)
    denied = await store.count_denied(scope.tenant_id, scope.group_list)
    return RetrievalResult(hits=hits, denied_count=denied)
