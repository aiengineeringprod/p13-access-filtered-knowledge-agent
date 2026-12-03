"""Engine construction and schema. Vector DDL is explicit SQL, not generated ORM metadata.

Every chunk row carries a copy of its document's allowed_groups, so the retrieval query
filters a single table with one predicate (no join is needed to enforce access).
Documents are never updated in place, so the copy cannot drift.
"""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

# Each statement runs separately (asyncpg rejects multi-statement prepared SQL).
SCHEMA_STATEMENTS: tuple[str, ...] = (
    "CREATE EXTENSION IF NOT EXISTS vector",
    """
    CREATE TABLE IF NOT EXISTS documents_v1 (
      id uuid PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      caller_id varchar(80) NOT NULL,
      filename varchar(255) NOT NULL,
      content_hash char(64) NOT NULL,
      allowed_groups text[] NOT NULL CHECK (cardinality(allowed_groups) BETWEEN 1 AND 8),
      chunk_count integer NOT NULL DEFAULT 0 CHECK (chunk_count >= 0),
      embedding_model varchar(80) NOT NULL,
      created_at timestamptz NOT NULL,
      CONSTRAINT uq_document_tenant_hash UNIQUE (tenant_id, content_hash)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS chunks_v1 (
      id bigserial PRIMARY KEY,
      document_id uuid NOT NULL REFERENCES documents_v1(id) ON DELETE CASCADE,
      tenant_id varchar(80) NOT NULL,
      allowed_groups text[] NOT NULL,
      chunk_index integer NOT NULL CHECK (chunk_index >= 0),
      content text NOT NULL,
      content_hash char(64) NOT NULL,
      embedding vector(384) NOT NULL,
      embedding_model varchar(80) NOT NULL,
      CONSTRAINT uq_chunk_position UNIQUE (document_id, chunk_index)
    )
    """,
    "CREATE INDEX IF NOT EXISTS chunks_tenant_idx ON chunks_v1 (tenant_id)",
    "CREATE INDEX IF NOT EXISTS chunks_groups_gin ON chunks_v1 USING gin (allowed_groups)",
    "CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw ON chunks_v1 "
    "USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)",
    """
    CREATE TABLE IF NOT EXISTS agent_runs_v1 (
      id uuid PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      caller_id varchar(80) NOT NULL,
      idempotency_key varchar(128) NOT NULL,
      purpose varchar(200) NOT NULL,
      question text NOT NULL,
      status varchar(32) NOT NULL,
      error_code varchar(64),
      answer text NOT NULL,
      policy_version varchar(40) NOT NULL,
      groups text[] NOT NULL,
      denied_chunk_count integer NOT NULL DEFAULT 0,
      visible_candidates integer NOT NULL DEFAULT 0,
      quarantined_count integer NOT NULL DEFAULT 0,
      retrieved jsonb NOT NULL,
      citations jsonb NOT NULL,
      trace jsonb NOT NULL,
      latency_ms integer NOT NULL,
      request_id varchar(64) NOT NULL,
      created_at timestamptz NOT NULL,
      CONSTRAINT uq_run_idempotency UNIQUE (tenant_id, caller_id, idempotency_key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_events_v1 (
      id bigserial PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      caller_id varchar(80) NOT NULL,
      action varchar(40) NOT NULL,
      resource varchar(80) NOT NULL,
      outcome varchar(32) NOT NULL,
      policy_version varchar(40) NOT NULL,
      request_id varchar(64),
      created_at timestamptz NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS audit_tenant_idx ON audit_events_v1 (tenant_id, created_at)",
)


def create_engine_for(database_url: str) -> AsyncEngine:
    return create_async_engine(
        database_url,
        pool_pre_ping=True,
        pool_timeout=5,
        connect_args={"timeout": 5, "command_timeout": 10},
    )


async def initialize_schema(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        for statement in SCHEMA_STATEMENTS:
            await connection.execute(text(statement))


async def vector_extension_ready(engine: AsyncEngine) -> bool:
    async with engine.connect() as connection:
        found = await connection.scalar(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'"))
    return found is not None
