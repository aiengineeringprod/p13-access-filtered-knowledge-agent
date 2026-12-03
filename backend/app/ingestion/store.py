"""Stage 4 - store, and the enforcement point for access control in retrieval.

Every read or write that touches a document or chunk carries the caller's tenant and
groups in the SQL text. The predicate is `tenant_id = :tenant AND allowed_groups && :groups`
and it is part of the WHERE clause, so the database never returns a denied row. Python
never receives denied content, so it cannot leak through a later filter bug or a prompt.

Vector search runs `ORDER BY embedding <=> :query` under the same WHERE clause. With a
restrictive filter, the HNSW index can stop early, so the search transaction enables
`hnsw.iterative_scan` (pgvector 0.8+) to keep returning up to top_k visible rows.

Idempotency: documents are unique on (tenant_id, content_hash). A duplicate writes nothing.
The commit is one transaction, so a failed run never leaves a partial document.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine


class CommitOutcomeUnknown(Exception):
    """The COMMIT statement was sent, but its result was not received."""


class DatabaseUnavailable(Exception):
    """Failed before commit. Nothing was stored."""


@dataclass(frozen=True)
class ChunkRecord:
    index: int
    text: str
    content_hash: str
    vector: list[float]


def vector_literal(values: list[float]) -> str:
    return "[" + ",".join(f"{value:.8f}" for value in values) + "]"


def _uuid(value: str) -> UUID:
    try:
        return UUID(value)
    except ValueError:
        return UUID(int=0)  # matches no row; does not reveal whether the format was wrong


def _json(value):
    """jsonb arrives as text through raw SQL on some driver versions and as parsed data on others."""
    return json.loads(value) if isinstance(value, str) else value


class VectorStore:
    def __init__(self, engine: AsyncEngine, embedding_model: str) -> None:
        self.engine = engine
        self.embedding_model = embedding_model

    # ---- documents -------------------------------------------------------------------

    async def find_by_hash(self, tenant_id: str, content_hash: str) -> dict | None:
        async with self.engine.connect() as connection:
            row = (
                (
                    await connection.execute(
                        text(
                            "SELECT id, allowed_groups, chunk_count FROM documents_v1 "
                            "WHERE tenant_id = :tenant AND content_hash = :hash"
                        ),
                        {"tenant": tenant_id, "hash": content_hash},
                    )
                )
                .mappings()
                .first()
            )
        return None if row is None else {**row, "id": str(row["id"]), "allowed_groups": list(row["allowed_groups"])}

    async def commit(
        self,
        *,
        tenant_id: str,
        caller_id: str,
        filename: str,
        content_hash: str,
        allowed_groups: list[str],
        chunks: list[ChunkRecord],
    ) -> tuple[str, bool, list[str]]:
        """Returns (document_id, created, stored_groups). A duplicate returns created=False."""
        document_id = uuid4()
        now = datetime.now(UTC)
        async with self.engine.connect() as connection:
            transaction = await connection.begin()
            try:
                inserted = await connection.scalar(
                    text(
                        "INSERT INTO documents_v1 (id, tenant_id, caller_id, filename, content_hash, "
                        "allowed_groups, chunk_count, embedding_model, created_at) "
                        "VALUES (:id, :tenant, :caller, :filename, :hash, CAST(:groups AS text[]), "
                        ":count, :model, :now) "
                        "ON CONFLICT (tenant_id, content_hash) DO NOTHING RETURNING id"
                    ),
                    {
                        "id": document_id,
                        "tenant": tenant_id,
                        "caller": caller_id,
                        "filename": filename,
                        "hash": content_hash,
                        "groups": allowed_groups,
                        "count": len(chunks),
                        "model": self.embedding_model,
                        "now": now,
                    },
                )
                if inserted is None:
                    await transaction.rollback()
                    existing = await self.find_by_hash(tenant_id, content_hash)
                    if existing is None:
                        raise DatabaseUnavailable("Conflicting document vanished during commit")
                    return existing["id"], False, existing["allowed_groups"]
                if chunks:
                    await connection.execute(
                        text(
                            "INSERT INTO chunks_v1 (document_id, tenant_id, allowed_groups, chunk_index, "
                            "content, content_hash, embedding, embedding_model) "
                            "VALUES (:doc, :tenant, CAST(:groups AS text[]), :index, :content, :hash, "
                            "CAST(:embedding AS vector), :model)"
                        ),
                        [
                            {
                                "doc": document_id,
                                "tenant": tenant_id,
                                "groups": allowed_groups,
                                "index": chunk.index,
                                "content": chunk.text,
                                "hash": chunk.content_hash,
                                "embedding": vector_literal(chunk.vector),
                                "model": self.embedding_model,
                            }
                            for chunk in chunks
                        ],
                    )
            except SQLAlchemyError as exc:
                await transaction.rollback()
                raise DatabaseUnavailable("Database write failed before commit") from exc
            try:
                await transaction.commit()
            except SQLAlchemyError as exc:
                raise CommitOutcomeUnknown("COMMIT result not received") from exc
        return str(document_id), True, list(allowed_groups)

    async def list_visible(self, tenant_id: str, groups: list[str]) -> list[dict]:
        if not groups:
            return []
        async with self.engine.connect() as connection:
            rows = (
                (
                    await connection.execute(
                        text(
                            "SELECT id, filename, allowed_groups, content_hash, chunk_count, embedding_model, "
                            "created_at FROM documents_v1 "
                            "WHERE tenant_id = :tenant AND allowed_groups && CAST(:groups AS text[]) "
                            "ORDER BY created_at DESC LIMIT 100"
                        ),
                        {"tenant": tenant_id, "groups": groups},
                    )
                )
                .mappings()
                .all()
            )
        return [{**row, "id": str(row["id"]), "allowed_groups": list(row["allowed_groups"])} for row in rows]

    async def get_visible(self, tenant_id: str, document_id: str, groups: list[str]) -> dict | None:
        if not groups:
            return None
        async with self.engine.connect() as connection:
            row = (
                (
                    await connection.execute(
                        text(
                            "SELECT id, filename, allowed_groups, content_hash, chunk_count, embedding_model, "
                            "created_at FROM documents_v1 "
                            "WHERE tenant_id = :tenant AND id = :id AND allowed_groups && CAST(:groups AS text[])"
                        ),
                        {"tenant": tenant_id, "id": _uuid(document_id), "groups": groups},
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                return None
            chunks = (
                (
                    await connection.execute(
                        text(
                            "SELECT chunk_index, content, length(content) AS char_count FROM chunks_v1 "
                            "WHERE tenant_id = :tenant AND document_id = :id "
                            "AND allowed_groups && CAST(:groups AS text[]) ORDER BY chunk_index"
                        ),
                        {"tenant": tenant_id, "id": _uuid(document_id), "groups": groups},
                    )
                )
                .mappings()
                .all()
            )
        return {
            **row,
            "id": str(row["id"]),
            "allowed_groups": list(row["allowed_groups"]),
            "chunks": [dict(chunk) for chunk in chunks],
        }

    async def delete_visible(self, tenant_id: str, document_id: str, groups: list[str]) -> bool:
        if not groups:
            return False
        async with self.engine.begin() as connection:
            result = await connection.execute(
                text(
                    "DELETE FROM documents_v1 WHERE tenant_id = :tenant AND id = :id "
                    "AND allowed_groups && CAST(:groups AS text[])"
                ),
                {"tenant": tenant_id, "id": _uuid(document_id), "groups": groups},
            )
        return result.rowcount == 1

    # ---- retrieval -------------------------------------------------------------------

    async def search_visible(
        self, tenant_id: str, groups: list[str], query_vector: list[float], top_k: int
    ) -> list[dict]:
        """Nearest chunks the caller may read. The group predicate is in the WHERE clause, before ORDER BY."""
        if not groups:
            return []  # deny by default: no groups means no rows, and no query is sent
        literal = vector_literal(query_vector)
        async with self.engine.connect() as connection:
            await connection.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
            rows = (
                (
                    await connection.execute(
                        text(
                            "SELECT c.id AS chunk_id, c.document_id, d.filename, c.chunk_index, c.content, "
                            "c.allowed_groups, "
                            "1 - (c.embedding <=> CAST(:query AS vector)) AS score "
                            "FROM chunks_v1 c JOIN documents_v1 d ON d.id = c.document_id "
                            "WHERE c.tenant_id = :tenant AND c.allowed_groups && CAST(:groups AS text[]) "
                            "ORDER BY c.embedding <=> CAST(:query AS vector) LIMIT :k"
                        ),
                        {"query": literal, "tenant": tenant_id, "groups": groups, "k": top_k},
                    )
                )
                .mappings()
                .all()
            )
        return [
            {**row, "document_id": str(row["document_id"]), "allowed_groups": list(row["allowed_groups"])}
            for row in rows
        ]

    async def count_denied(self, tenant_id: str, groups: list[str]) -> int:
        """Count only. Denied rows are counted in SQL and their content is never selected."""
        async with self.engine.connect() as connection:
            count = await connection.scalar(
                text(
                    "SELECT count(*) FROM chunks_v1 WHERE tenant_id = :tenant "
                    "AND NOT (allowed_groups && CAST(:groups AS text[]))"
                ),
                {"tenant": tenant_id, "groups": groups or []},
            )
        return int(count or 0)

    async def explain_search(self, query_vector: list[float], top_k: int) -> str:
        """Plan for the search query with sequential scans disabled, to prove index use."""
        async with self.engine.connect() as connection:
            await connection.execute(text("SET LOCAL enable_seqscan = off"))
            rows = await connection.execute(
                text("EXPLAIN SELECT id FROM chunks_v1 ORDER BY embedding <=> CAST(:query AS vector) LIMIT :k"),
                {"query": vector_literal(query_vector), "k": top_k},
            )
            plan = "\n".join(str(row[0]) for row in rows)
            await connection.rollback()
        return plan

    # ---- agent runs and audit ----------------------------------------------------------

    async def save_run(self, run: dict, audit: dict) -> tuple[dict, bool]:
        """Insert a run and its audit event in one transaction. Returns (run_row, created)."""
        async with self.engine.connect() as connection:
            transaction = await connection.begin()
            try:
                inserted = await connection.scalar(
                    text(
                        "INSERT INTO agent_runs_v1 (id, tenant_id, caller_id, idempotency_key, purpose, question, "
                        "status, error_code, answer, policy_version, groups, denied_chunk_count, "
                        "visible_candidates, quarantined_count, retrieved, citations, trace, latency_ms, "
                        "request_id, created_at) VALUES (:id, :tenant, :caller, :key, :purpose, :question, "
                        ":status, :error_code, :answer, :policy, CAST(:groups AS text[]), :denied, :visible, "
                        ":quarantined, CAST(:retrieved AS jsonb), CAST(:citations AS jsonb), "
                        "CAST(:trace AS jsonb), :latency, :request_id, :created) "
                        "ON CONFLICT (tenant_id, caller_id, idempotency_key) DO NOTHING RETURNING id"
                    ),
                    {
                        **run,
                        "retrieved": json.dumps(run["retrieved"]),
                        "citations": json.dumps(run["citations"]),
                        "trace": json.dumps(run["trace"]),
                    },
                )
                if inserted is None:
                    await transaction.rollback()
                    existing = await self.get_run_by_key(run["tenant"], run["caller"], run["key"])
                    if existing is None:
                        raise DatabaseUnavailable("Conflicting run vanished during commit")
                    return existing, False
                await connection.execute(
                    text(
                        "INSERT INTO audit_events_v1 (tenant_id, caller_id, action, resource, outcome, "
                        "policy_version, request_id, created_at) VALUES (:tenant, :caller, :action, :resource, "
                        ":outcome, :policy, :request_id, :created)"
                    ),
                    audit,
                )
            except SQLAlchemyError as exc:
                await transaction.rollback()
                raise DatabaseUnavailable("Run write failed before commit") from exc
            try:
                await transaction.commit()
            except SQLAlchemyError as exc:
                raise CommitOutcomeUnknown("COMMIT result not received") from exc
        return await self.get_run(run["tenant"], run["caller"], str(run["id"])), True

    async def get_run(self, tenant_id: str, caller_id: str, run_id: str) -> dict | None:
        return await self._one_run(
            "WHERE tenant_id = :tenant AND caller_id = :caller AND id = :id",
            {"tenant": tenant_id, "caller": caller_id, "id": _uuid(run_id)},
        )

    async def get_run_by_key(self, tenant_id: str, caller_id: str, key: str) -> dict | None:
        return await self._one_run(
            "WHERE tenant_id = :tenant AND caller_id = :caller AND idempotency_key = :key",
            {"tenant": tenant_id, "caller": caller_id, "key": key},
        )

    async def _one_run(self, where: str, params: dict) -> dict | None:
        async with self.engine.connect() as connection:
            row = (await connection.execute(text(f"SELECT * FROM agent_runs_v1 {where}"), params)).mappings().first()
        if row is None:
            return None
        return {
            **row,
            "id": str(row["id"]),
            "groups": list(row["groups"]),
            "retrieved": _json(row["retrieved"]),
            "citations": _json(row["citations"]),
            "trace": _json(row["trace"]),
        }

    async def list_runs(self, tenant_id: str, caller_id: str, limit: int = 50) -> list[dict]:
        async with self.engine.connect() as connection:
            rows = (
                (
                    await connection.execute(
                        text(
                            "SELECT id, status, error_code, question, purpose, denied_chunk_count, "
                            "visible_candidates, latency_ms, created_at FROM agent_runs_v1 "
                            "WHERE tenant_id = :tenant AND caller_id = :caller "
                            "ORDER BY created_at DESC LIMIT :limit"
                        ),
                        {"tenant": tenant_id, "caller": caller_id, "limit": limit},
                    )
                )
                .mappings()
                .all()
            )
        return [{**row, "id": str(row["id"])} for row in rows]

    async def record_audit(
        self,
        *,
        tenant_id: str,
        caller_id: str,
        action: str,
        resource: str,
        outcome: str,
        policy_version: str,
        request_id: str | None,
    ) -> None:
        async with self.engine.begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO audit_events_v1 (tenant_id, caller_id, action, resource, outcome, policy_version, "
                    "request_id, created_at) VALUES (:tenant, :caller, :action, :resource, :outcome, :policy, "
                    ":request_id, :created)"
                ),
                {
                    "tenant": tenant_id,
                    "caller": caller_id,
                    "action": action,
                    "resource": resource,
                    "outcome": outcome,
                    "policy": policy_version,
                    "request_id": request_id,
                    "created": datetime.now(UTC),
                },
            )

    async def list_audit(self, tenant_id: str, limit: int = 100) -> list[dict]:
        async with self.engine.connect() as connection:
            rows = (
                (
                    await connection.execute(
                        text(
                            "SELECT id, caller_id, action, resource, outcome, policy_version, request_id, created_at "
                            "FROM audit_events_v1 WHERE tenant_id = :tenant ORDER BY id DESC LIMIT :limit"
                        ),
                        {"tenant": tenant_id, "limit": limit},
                    )
                )
                .mappings()
                .all()
            )
        return [dict(row) for row in rows]
