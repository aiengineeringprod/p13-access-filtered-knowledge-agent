"""Ingestion pipeline: load -> chunk -> embed -> store, with recorded stages.

Permissions are checked before this runs (API layer). The pipeline only moves content.
A duplicate (same tenant, same content hash) skips chunk and embed and writes nothing.
"""

import asyncio
import hashlib
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime

from ..contracts import PipelineFailure
from .chunk import chunk_text
from .embed import Embedder
from .load import load_text, sanitize_filename
from .store import ChunkRecord, CommitOutcomeUnknown, DatabaseUnavailable, VectorStore


@dataclass
class StageRecord:
    name: str
    status: str
    duration_ms: int
    detail: str = ""


@dataclass
class IngestOutcome:
    outcome: str  # created | unchanged
    document: dict
    stages: list[StageRecord] = field(default_factory=list)


class IngestionPipeline:
    def __init__(
        self,
        *,
        store: VectorStore,
        embedder: Embedder,
        max_bytes: int,
        chunk_max_chars: int,
        embed_timeout_seconds: float,
    ) -> None:
        self.store = store
        self.embedder = embedder
        self.max_bytes = max_bytes
        self.chunk_max_chars = chunk_max_chars
        self.embed_timeout_seconds = embed_timeout_seconds

    async def ingest(
        self, *, tenant_id: str, caller_id: str, filename: str, raw_text: str, allowed_groups: list[str]
    ) -> IngestOutcome:
        stages: list[StageRecord] = []

        started = time.perf_counter()
        safe_name = sanitize_filename(filename)
        text = load_text(raw_text, self.max_bytes)
        content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        stages.append(StageRecord("load", "completed", _ms(started), f"{len(text)} characters"))

        existing = await self.store.find_by_hash(tenant_id, content_hash)
        if existing is not None:
            if sorted(existing["allowed_groups"]) != sorted(allowed_groups):
                raise PipelineFailure(
                    "ACL_CONFLICT",
                    "Identical content already exists with different access groups",
                    status="conflict",
                )
            for name in ("chunk", "embed"):
                stages.append(StageRecord(name, "skipped", 0, "identical content already stored"))
            stages.append(StageRecord("store", "skipped", 0, "unchanged"))
            document = await self._view(
                existing["id"], safe_name, allowed_groups, content_hash, existing["chunk_count"]
            )
            return IngestOutcome("unchanged", document, stages)

        started = time.perf_counter()
        chunks = chunk_text(text, self.chunk_max_chars)
        stages.append(StageRecord("chunk", "completed", _ms(started), f"{len(chunks)} chunks"))

        started = time.perf_counter()
        try:
            vectors = await asyncio.wait_for(self.embedder.embed(chunks), timeout=self.embed_timeout_seconds)
        except TimeoutError as exc:
            raise PipelineFailure("DEPENDENCY_TIMEOUT", "Embedding exceeded the stage deadline") from exc
        stages.append(StageRecord("embed", "completed", _ms(started), f"{len(vectors)} vectors"))

        started = time.perf_counter()
        records = [
            ChunkRecord(index=i, text=chunk, content_hash=hashlib.sha256(chunk.encode()).hexdigest(), vector=vector)
            for i, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
        ]
        created_at = datetime.now(UTC)
        try:
            document_id, created, stored_groups = await self.store.commit(
                tenant_id=tenant_id,
                caller_id=caller_id,
                filename=safe_name,
                content_hash=content_hash,
                allowed_groups=allowed_groups,
                chunks=records,
            )
        except CommitOutcomeUnknown as exc:
            raise PipelineFailure(
                "UNKNOWN_OUTCOME",
                "Commit outcome unknown. Re-submit identical content to reconcile.",
                status="unknown_outcome",
            ) from exc
        except DatabaseUnavailable as exc:
            raise PipelineFailure("STORE_UNAVAILABLE", "Document store is unavailable; nothing was stored") from exc
        if not created:
            stages.append(StageRecord("store", "skipped", _ms(started), "lost a race to an identical upload"))
            if sorted(stored_groups) != sorted(allowed_groups):
                raise PipelineFailure(
                    "ACL_CONFLICT", "Identical content already exists with different access groups", status="conflict"
                )
            outcome = "unchanged"
        else:
            stages.append(StageRecord("store", "completed", _ms(started), f"{len(records)} chunks in one transaction"))
            outcome = "created"
        document = {
            "id": document_id,
            "filename": safe_name,
            "allowed_groups": stored_groups,
            "content_hash": content_hash,
            "chunk_count": len(records) if created else 0,
            "embedding_model": self.embedder.name,
            "created_at": created_at,
        }
        return IngestOutcome(outcome, document, stages)

    async def _view(self, document_id: str, filename: str, groups: list[str], digest: str, chunk_count: int) -> dict:
        return {
            "id": document_id,
            "filename": filename,
            "allowed_groups": sorted(groups),
            "content_hash": digest,
            "chunk_count": chunk_count,
            "embedding_model": self.embedder.name,
            "created_at": datetime.now(UTC),
        }


def _ms(started: float) -> int:
    return max(0, round((time.perf_counter() - started) * 1000))
