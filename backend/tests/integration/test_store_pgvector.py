"""pgvector integration: schema, index use, the group predicate in SQL, idempotency and failure atomicity.

Requires TEST_DATABASE_URL pointing at an isolated database named p13_test*.
"""

import hashlib
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.access.policy import AccessScope, may_read
from app.db import create_engine_for, initialize_schema
from app.ingestion.embed import FixtureEmbedder, hash_embed
from app.ingestion.store import ChunkRecord, CommitOutcomeUnknown, DatabaseUnavailable, VectorStore
from tests.helpers import database_url

MODEL = "fixture-feature-hash-384"


@pytest.fixture
async def store():
    engine = create_engine_for(database_url())
    await initialize_schema(engine)
    yield VectorStore(engine, embedding_model=MODEL)
    await engine.dispose()


def chunk(index, body):
    return ChunkRecord(
        index=index, text=body, content_hash=hashlib.sha256(body.encode()).hexdigest(), vector=hash_embed(body)
    )


async def add(store, tenant, groups, bodies, digest=None, filename="doc.md"):
    return await store.commit(
        tenant_id=tenant,
        caller_id="ana",
        filename=filename,
        content_hash=digest or uuid4().hex + uuid4().hex,
        allowed_groups=groups,
        chunks=[chunk(i, body) for i, body in enumerate(bodies)],
    )


async def test_schema_is_a_384_dimension_vector_with_hnsw_and_gin_indexes(store):
    async with store.engine.connect() as connection:
        column = await connection.scalar(
            text(
                "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
                "WHERE attrelid = 'chunks_v1'::regclass AND attname = 'embedding'"
            )
        )
        indexes = await connection.scalar(
            text("SELECT string_agg(indexdef, ' | ') FROM pg_indexes WHERE tablename = 'chunks_v1'")
        )
    assert column == "vector(384)"
    assert "USING hnsw" in indexes and "vector_cosine_ops" in indexes and "USING gin" in indexes


async def test_nearest_neighbour_search_uses_the_hnsw_index(store):
    plan = await store.explain_search(hash_embed("annual leave"), top_k=3)
    assert "chunks_embedding_hnsw" in plan


async def test_search_returns_only_chunks_whose_groups_overlap_the_caller(store):
    tenant = f"pg-{uuid4().hex[:8]}"
    await add(store, tenant, ["all-staff"], ["annual leave accrues monthly"], filename="leave.md")
    await add(store, tenant, ["hr"], ["salary band zeta for executives"], filename="salary.md")
    vector = hash_embed("salary band zeta for executives")
    hits = await store.search_visible(tenant, ["all-staff"], vector, top_k=5)
    assert [h["filename"] for h in hits] == ["leave.md"]
    reader = AccessScope("t", "c", "reader", ("all-staff",))
    assert all(may_read(reader, h["allowed_groups"]) for h in hits)


async def test_empty_groups_return_nothing_and_count_the_whole_tenant_as_denied(store):
    tenant = f"pg-{uuid4().hex[:8]}"
    await add(store, tenant, ["hr"], ["one two three"])
    await add(store, tenant, ["all-staff"], ["four five six"])
    assert await store.search_visible(tenant, [], hash_embed("one"), top_k=5) == []
    assert await store.count_denied(tenant, []) == 2


async def test_denied_count_counts_rows_outside_the_groups_and_never_selects_them(store):
    tenant = f"pg-{uuid4().hex[:8]}"
    await add(store, tenant, ["hr"], ["a1 b1", "a2 b2", "a3 b3"])
    await add(store, tenant, ["finance"], ["c1 d1"])
    await add(store, tenant, ["hr", "finance"], ["e1 f1"])
    assert await store.count_denied(tenant, ["hr"]) == 1
    assert await store.count_denied(tenant, ["finance"]) == 3
    assert await store.count_denied(tenant, ["hr", "finance"]) == 0


async def test_tenant_isolation_holds_even_with_the_same_group_name_and_content(store):
    tenant_a, tenant_b = f"pg-{uuid4().hex[:8]}", f"pg-{uuid4().hex[:8]}"
    shared = "identical policy text about travel"
    await add(store, tenant_a, ["hr"], [shared], digest="7" * 64)
    await add(store, tenant_b, ["hr"], [shared], digest="7" * 64)  # same hash, different tenant: allowed
    assert len(await store.search_visible(tenant_a, ["hr"], hash_embed(shared), 5)) == 1
    assert len(await store.search_visible(tenant_b, ["hr"], hash_embed(shared), 5)) == 1
    assert await store.count_denied(tenant_a, ["all-staff"]) == 1
    assert await store.count_denied(tenant_b, ["hr"]) == 0


async def test_iterative_scan_still_returns_top_k_visible_rows_under_a_selective_filter(store):
    tenant = f"pg-{uuid4().hex[:8]}"
    crowd = [f"general staff notice number {i} about the canteen menu" for i in range(60)]
    await add(store, tenant, ["all-staff"], crowd)
    await add(
        store,
        tenant,
        ["hr"],
        [
            "hr only: canteen menu for executives",
            "hr only: canteen menu for managers",
            "hr only: canteen menu for interns",
        ],
    )
    hits = await store.search_visible(tenant, ["hr"], hash_embed("canteen menu notice"), top_k=3)
    assert len(hits) == 3
    assert all("hr only" in h["content"] for h in hits)


async def test_commit_is_idempotent_on_tenant_and_content_hash(store):
    tenant, digest = f"pg-{uuid4().hex[:8]}", "a" * 64
    first_id, created, _ = await add(store, tenant, ["hr"], ["first chunk body"], digest=digest)
    second_id, created_again, _ = await add(store, tenant, ["hr"], ["first chunk body"], digest=digest)
    assert created is True and created_again is False and first_id == second_id
    async with store.engine.connect() as connection:
        count = await connection.scalar(
            text("SELECT count(*) FROM chunks_v1 WHERE document_id = :id"), {"id": first_id}
        )
    assert count == 1


async def test_a_failed_write_leaves_no_partial_document(store):
    tenant = f"pg-{uuid4().hex[:8]}"
    bad = ChunkRecord(index=0, text="wrong dimension", content_hash="b" * 64, vector=[0.1, 0.2, 0.3])
    with pytest.raises(DatabaseUnavailable):
        await store.commit(
            tenant_id=tenant,
            caller_id="ana",
            filename="bad.md",
            content_hash="c" * 64,
            allowed_groups=["hr"],
            chunks=[bad],
        )
    assert await store.find_by_hash(tenant, "c" * 64) is None


async def test_run_rows_are_scoped_to_their_creator_and_idempotent(store):
    tenant = f"pg-{uuid4().hex[:8]}"
    from datetime import UTC, datetime

    run_id = uuid4()
    now = datetime.now(UTC)
    row = {
        "id": run_id,
        "tenant": tenant,
        "caller": "ana",
        "key": "k-1",
        "purpose": "a purpose here",
        "question": "q?",
        "status": "answered",
        "error_code": None,
        "answer": "A [1]",
        "policy": "p",
        "groups": ["hr"],
        "denied": 2,
        "visible": 1,
        "quarantined": 0,
        "retrieved": [],
        "citations": [],
        "trace": [],
        "latency": 5,
        "request_id": "r",
        "created": now,
    }
    audit = {
        "tenant": tenant,
        "caller": "ana",
        "action": "agent_run",
        "resource": "agent_run/x",
        "outcome": "answered",
        "policy": "p",
        "request_id": "r",
        "created": now,
    }
    saved, created = await store.save_run(row, audit)
    again, created_again = await store.save_run({**row, "id": uuid4()}, audit)
    assert created is True and created_again is False and again["id"] == saved["id"]
    assert await store.get_run(tenant, "ben", saved["id"]) is None  # another caller in the tenant cannot read it
    assert (await store.get_run(tenant, "ana", saved["id"]))["denied_chunk_count"] == 2


async def test_unknown_commit_outcome_is_reported_as_such(store, monkeypatch):
    from sqlalchemy.ext.asyncio import AsyncConnection

    original = AsyncConnection.begin

    class FlakyTransaction:
        def __init__(self, inner):
            self.inner = inner

        def __getattr__(self, name):
            return getattr(self.inner, name)

        async def commit(self):
            from sqlalchemy.exc import OperationalError

            await self.inner.commit()  # the server committed...
            raise OperationalError("COMMIT", {}, Exception("connection lost after COMMIT was sent"))

    async def begin(self, *args, **kwargs):
        return FlakyTransaction(await original(self, *args, **kwargs))

    monkeypatch.setattr(AsyncConnection, "begin", begin)
    tenant = f"pg-{uuid4().hex[:8]}"
    with pytest.raises(CommitOutcomeUnknown):
        await store.commit(
            tenant_id=tenant,
            caller_id="ana",
            filename="u.md",
            content_hash="e" * 64,
            allowed_groups=["hr"],
            chunks=[chunk(0, "unknown outcome body")],
        )
    monkeypatch.setattr(AsyncConnection, "begin", original)
    # Replaying the same content after the ambiguous commit reconciles to the stored document.
    doc_id, created, _ = await store.commit(
        tenant_id=tenant,
        caller_id="ana",
        filename="u.md",
        content_hash="e" * 64,
        allowed_groups=["hr"],
        chunks=[chunk(0, "unknown outcome body")],
    )
    assert created is False and doc_id


async def test_fixture_embedder_matches_the_store_dimension():
    vectors = await FixtureEmbedder().embed(["dimension check"])
    assert len(vectors[0]) == 384
