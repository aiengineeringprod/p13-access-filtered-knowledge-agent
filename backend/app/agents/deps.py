"""Dependencies injected into nodes. Nodes never construct their own clients."""

from dataclasses import dataclass

from ..ingestion.embed import Embedder
from ..ingestion.store import VectorStore
from ..providers import AnswerModel


@dataclass(frozen=True)
class AgentDeps:
    store: VectorStore
    embedder: Embedder
    answer_model: AnswerModel
