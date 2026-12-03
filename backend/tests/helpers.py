"""Shared test identities, controlled dependencies and an in-memory store for unit tests.

Integration and adversarial tests need TEST_DATABASE_URL pointing at an isolated database
named p13_test*. They fail loudly rather than run against an unknown database.
"""

import asyncio
import math
import os
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest

from app.config import Settings
from app.contracts import Principal
from app.ingestion.embed import FixtureEmbedder, hash_embed
from app.main import create_app

# Keys are random-looking and at least 32 characters, as the configuration requires.
K_STEWARD = "test-steward-key-" + "a" * 32
K_CONTRIB = "test-contrib-key-" + "b" * 32
K_READER = "test-reader-key-" + "c" * 32
K_NOGROUP = "test-nogroup-key-" + "d" * 32
K_HR_READER = "test-hrreader-key-" + "e" * 32
K_OTHER = "test-other-tenant-key-" + "f" * 32

HR_SECRET = "SALARY-BAND-ZETA-7741"
FINANCE_SECRET = "FINANCE-CODE-OMEGA-2290"


def database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url or not url.rsplit("/", 1)[-1].startswith("p13_test"):
        pytest.fail("Set TEST_DATABASE_URL to an isolated PostgreSQL database named p13_test*")
    return url


def principals(tenant: str, other_tenant: str) -> dict[str, Principal]:
    return {
        K_STEWARD: Principal(tenant_id=tenant, caller_id="ana", role="steward", groups=["hr", "all-staff"]),
        K_CONTRIB: Principal(tenant_id=tenant, caller_id="ben", role="contributor", groups=["finance", "all-staff"]),
        K_READER: Principal(tenant_id=tenant, caller_id="cara", role="reader", groups=["all-staff"]),
        K_NOGROUP: Principal(tenant_id=tenant, caller_id="dan", role="reader", groups=[]),
        K_HR_READER: Principal(tenant_id=tenant, caller_id="hal", role="reader", groups=["hr"]),
        # Same group names as the first tenant: a cross-tenant leak would show up here.
        K_OTHER: Principal(tenant_id=other_tenant, caller_id="eve", role="steward", groups=["hr", "all-staff"]),
    }


CALLER_OF = {
    K_STEWARD: "ana",
    K_CONTRIB: "ben",
    K_READER: "cara",
    K_NOGROUP: "dan",
    K_HR_READER: "hal",
    K_OTHER: "eve",
}


def hdr(key: str, idempotency: str | None = None) -> dict[str, str]:
    headers = {"X-API-Key": key}
    if idempotency:
        headers["Idempotency-Key"] = idempotency
    return headers


def settings_for(url: str, keys: dict[str, Principal], **overrides) -> Settings:
    return Settings(database_url=url, auth_keys=keys, **overrides)


class SlowEmbedder(FixtureEmbedder):
    def __init__(self, delay: float):
        self.delay = delay

    async def embed(self, texts):
        await asyncio.sleep(self.delay)
        return await super().embed(texts)


class BrokenEmbedder(FixtureEmbedder):
    async def embed(self, texts):
        from app.contracts import PipelineFailure

        raise PipelineFailure("DEPENDENCY_TIMEOUT", "Embedding request timed out")


class CountingModel:
    """Answer model double: records calls and returns a fixed answer."""

    name = "counting-double"

    def __init__(self, answer: str = ""):
        self.answer_text = answer
        self.calls = 0

    async def answer(self, question, passages):
        self.calls += 1
        return self.answer_text


@asynccontextmanager
async def running_app(embedder=None, answer_model=None, **overrides):
    url = database_url()
    tenant, other = f"t-{uuid4().hex[:12]}", f"o-{uuid4().hex[:12]}"
    settings = settings_for(url, principals(tenant, other), **overrides)
    app = create_app(settings, embedder or FixtureEmbedder(), answer_model)
    from httpx import ASGITransport, AsyncClient

    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
            yield http, app, tenant, other


class InMemoryStore:
    """Same access predicate as the SQL, in Python. Only for graph unit tests; SQL is tested against pgvector."""

    def __init__(self):
        self.rows: list[dict] = []

    def add(self, tenant, groups, text, document_id="doc-1", filename="doc.md", chunk_id=None):
        self.rows.append(
            {
                "tenant": tenant,
                "allowed_groups": list(groups),
                "content": text,
                "vector": hash_embed(text),
                "document_id": document_id,
                "filename": filename,
                "chunk_id": chunk_id or len(self.rows) + 1,
                "chunk_index": 0,
            }
        )

    async def search_visible(self, tenant_id, groups, query_vector, top_k):
        if not groups:
            return []
        visible = [r for r in self.rows if r["tenant"] == tenant_id and set(r["allowed_groups"]) & set(groups)]
        scored = []
        for row in visible:
            dot = sum(a * b for a, b in zip(row["vector"], query_vector, strict=True))
            scored.append({**row, "score": dot, "allowed_groups": row["allowed_groups"]})
        scored.sort(key=lambda r: r["score"], reverse=True)
        return [{k: v for k, v in r.items() if k not in ("tenant", "vector")} for r in scored[:top_k]]

    async def count_denied(self, tenant_id, groups):
        return sum(1 for r in self.rows if r["tenant"] == tenant_id and not (set(r["allowed_groups"]) & set(groups)))


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True)) / (
        math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)) or 1.0
    )
