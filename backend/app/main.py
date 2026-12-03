"""FastAPI entry point: authentication, roles, access scope, routes and OpenAPI metadata.

Identity comes from the X-API-Key credential only. A request body may repeat tenant_id and
caller_id, but a mismatch is refused. Groups come from the credential too, never the body.
"""

import asyncio
import hmac
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import SQLAlchemyError

from .access.policy import DELETE_ROLES, POLICY_VERSION, may_assign, may_delete, may_write, scope_for
from .agents.deps import AgentDeps
from .agents.nodes.screen_context import looks_like_instruction
from .agents.runner import build_runner
from .config import Settings
from .contracts import (
    AgentRunRequest,
    AgentRunView,
    AuditEvent,
    ChunkEvidence,
    ChunkPreview,
    DocumentDetail,
    DocumentSubmission,
    DocumentView,
    DomainError,
    ErrorResponse,
    IngestionResult,
    PipelineFailure,
    Principal,
    RunSummary,
    SearchRequest,
    SearchResponse,
    http_status_for,
)
from .db import create_engine_for, initialize_schema, vector_extension_ready
from .ingestion.embed import EMBEDDING_DIMENSION
from .ingestion.pipeline import IngestionPipeline
from .ingestion.store import VectorStore
from .limits import RunLimiter
from .providers import build_answer_model, build_embedder
from .telemetry import access_denials, configure_tracing, denied_chunks
from .tools.search_chunks import search_chunks

logger = logging.getLogger("p13")
api_key = APIKeyHeader(name="X-API-Key", auto_error=False)
APP_ROOT = Path(__file__).resolve().parent
VERSION = "1.0.0"

# Allowlist for the Code Explained page. Nothing outside this map is readable.
CODE_MODULES: dict[str, str] = {
    "policy": "access/policy.py",
    "store": "ingestion/store.py",
    "pipeline": "ingestion/pipeline.py",
    "search_tool": "tools/search_chunks.py",
    "graph": "agents/graph.py",
    "guard": "agents/guard.py",
    "validate": "agents/nodes/validate_request.py",
    "resolve": "agents/nodes/resolve_access.py",
    "retrieve": "agents/nodes/retrieve_chunks.py",
    "screen": "agents/nodes/screen_context.py",
    "compose": "agents/nodes/compose_answer.py",
    "verify": "agents/nodes/verify_citations.py",
    "runner": "agents/runner.py",
    "api": "main.py",
}


def preview(text: str, limit: int = 160) -> str:
    return text if len(text) <= limit else text[:limit] + "..."


async def authenticate(request: Request, key: Annotated[str | None, Depends(api_key)]) -> Principal:
    if key:
        for configured, principal in request.app.state.settings.auth_keys.items():
            if hmac.compare_digest(key, configured):
                return principal
    raise DomainError(401, "AUTHENTICATION_REQUIRED", "Provide a valid X-API-Key")


Identity = Annotated[Principal, Depends(authenticate)]
IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=1,
        max_length=128,
        pattern=r"^[\w.-]+$",
        description="Client-generated key. Replays with the same key and body return the stored run.",
    ),
]
DocumentId = Annotated[str, PathParam(min_length=1, max_length=64, description="Document UUID")]


def check_identity(tenant_id: str, caller_id: str, principal: Principal) -> None:
    if tenant_id != principal.tenant_id or caller_id != principal.caller_id:
        access_denials.labels(code="IDENTITY_MISMATCH").inc()
        raise DomainError(403, "IDENTITY_MISMATCH", "Tenant and caller must match the credential")


def create_app(
    settings: Settings | None = None,
    embedder=None,
    answer_model=None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configured = settings or Settings.from_env()
        engine = create_engine_for(configured.database_url)
        active_embedder = embedder or build_embedder(configured)
        active_model = answer_model or build_answer_model(configured)
        store = VectorStore(engine, embedding_model=active_embedder.name)
        pipeline = IngestionPipeline(
            store=store,
            embedder=active_embedder,
            max_bytes=configured.max_document_bytes,
            chunk_max_chars=configured.chunk_max_chars,
            embed_timeout_seconds=configured.embedding_timeout_seconds,
        )
        deps = AgentDeps(store=store, embedder=active_embedder, answer_model=active_model)
        app.state.settings = configured
        app.state.engine = engine
        app.state.embedder = active_embedder
        app.state.store = store
        app.state.pipeline = pipeline
        app.state.runner = build_runner(deps, store, RunLimiter(configured.runs_per_minute))
        app.state.answer_model = active_model
        tracing = configure_tracing()
        try:
            await initialize_schema(engine)
            yield
        finally:
            await engine.dispose()
            if hasattr(active_embedder, "aclose"):
                await active_embedder.aclose()
            if hasattr(active_model, "aclose"):
                await active_model.aclose()
            if tracing:
                tracing.shutdown()

    app = FastAPI(
        title="P13 | Access-Filtered Knowledge Agent",
        version=VERSION,
        description=(
            "Ingest documents with access groups, then ask a LangGraph agent questions. Access is decided "
            "from the API key's tenant and groups and enforced in the retrieval SQL before ranking, so denied "
            "chunks are never read or returned. Answers cite only visible chunks, which are re-checked before "
            "the response. Every request requires X-API-Key. Agent runs are idempotent by Idempotency-Key."
        ),
        lifespan=lifespan,
        responses={
            code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 413, 422, 429, 500, 502, 503, 504)
        },
        swagger_ui_parameters={"persistAuthorization": False},
        openapi_tags=[
            {"name": "Operations", "description": "Liveness, readiness and metrics."},
            {"name": "Session", "description": "The identity and groups the credential resolves to."},
            {"name": "Documents", "description": "Ingest, list, read and delete documents by access group."},
            {"name": "Retrieval", "description": "The search tool, with its access filter visible in the response."},
            {"name": "Agent", "description": "LangGraph agent runs, their trace, citations and audit."},
            {"name": "Audit", "description": "Steward-only audit events for the tenant."},
            {"name": "Learning", "description": "Allowlisted source for the Code Explained page."},
        ],
    )

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def error_response(request: Request, status: int, code: str, message: str):
        return JSONResponse(
            status_code=status,
            content={
                "error": {"code": code, "message": message},
                "request_id": getattr(request.state, "request_id", str(uuid4())),
            },
        )

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError):
        logger.warning("request_rejected code=%s request_id=%s", exc.code, request.state.request_id)
        return error_response(request, exc.status, exc.code, exc.message)

    @app.exception_handler(PipelineFailure)
    async def pipeline_failure(request: Request, exc: PipelineFailure):
        logger.warning("pipeline_failed code=%s request_id=%s", exc.code, request.state.request_id)
        return error_response(request, http_status_for(exc.code), exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never echo request values: they can contain personal data or content.
        fields = ", ".join(".".join(map(str, error["loc"])) for error in exc.errors())
        logger.warning("validation_rejected request_id=%s", request.state.request_id)
        return error_response(request, 422, "VALIDATION_FAILED", f"Invalid fields: {fields}")

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        logger.error("request_failed type=%s request_id=%s", type(exc).__name__, request.state.request_id)
        return error_response(request, 500, "INTERNAL_FAILURE", "See server logs using request_id")

    # ---- operations ----------------------------------------------------------------------

    @app.get("/health/live", tags=["Operations"], summary="Process liveness")
    async def live() -> dict[str, str]:
        return {"status": "alive", "version": VERSION}

    @app.get("/health/ready", tags=["Operations"], summary="Database and pgvector readiness")
    async def ready(request: Request) -> dict[str, str]:
        try:
            if not await vector_extension_ready(request.app.state.engine):
                raise DomainError(503, "VECTOR_EXTENSION_MISSING", "pgvector extension is not installed")
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            logger.error("readiness_failed type=%s", type(exc).__name__)
            raise DomainError(503, "DATABASE_UNAVAILABLE", "Database is not ready") from exc
        return {"status": "ready"}

    @app.get("/metrics", tags=["Operations"], summary="Steward-only Prometheus metrics")
    async def metrics(principal: Identity) -> Response:
        if principal.role != "steward":
            raise DomainError(403, "STEWARD_REQUIRED", "Metrics require a steward identity")
        return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

    @app.get("/api/v1/session", tags=["Session"], summary="Identity, groups and policy the credential resolves to")
    async def session(request: Request, principal: Identity) -> dict:
        scope = scope_for(principal)
        return {
            **principal.model_dump(),
            "policy_version": POLICY_VERSION,
            "provider": request.app.state.settings.provider,
            "embedding_model": request.app.state.embedder.name,
            "embedding_dimension": EMBEDDING_DIMENSION,
            "answer_model": request.app.state.answer_model.name,
            "can_write": may_write(scope),
            "can_delete": may_delete(scope),
        }

    @app.get("/api/v1/code/{module}", tags=["Learning"], summary="Allowlisted source for Code Explained")
    async def code(module: str, principal: Identity) -> dict[str, str]:
        relative = CODE_MODULES.get(module)
        if relative is None:
            raise DomainError(404, "MODULE_NOT_ALLOWED", "Module is not on the learning allowlist")
        return {
            "module": module,
            "path": f"backend/app/{relative}",
            "source": (APP_ROOT / relative).read_text(encoding="utf-8"),
        }

    # ---- documents -----------------------------------------------------------------------

    @app.post(
        "/api/v1/documents",
        response_model=IngestionResult,
        status_code=201,
        tags=["Documents"],
        summary="Ingest a document with the groups allowed to read it",
        description=(
            "Returns 201 when new content is stored and 200 when identical content already exists for the tenant "
            "(idempotent by content hash). The caller may only grant groups it holds (GROUP_NOT_HELD). Identical "
            "content with different groups is ACL_CONFLICT (409)."
        ),
        responses={200: {"model": IngestionResult, "description": "Unchanged: identical content already stored"}},
    )
    async def submit_document(body: DocumentSubmission, request: Request, response: Response, principal: Identity):
        check_identity(body.tenant_id, body.caller_id, principal)
        scope = scope_for(principal)
        if not may_write(scope):
            access_denials.labels(code="ROLE_REQUIRED").inc()
            raise DomainError(403, "ROLE_REQUIRED", "Ingestion requires contributor or steward role")
        if not may_assign(scope, body.allowed_groups):
            access_denials.labels(code="GROUP_NOT_HELD").inc()
            raise DomainError(403, "GROUP_NOT_HELD", "The caller does not hold every group in allowed_groups")
        outcome = await request.app.state.pipeline.ingest(
            tenant_id=principal.tenant_id,
            caller_id=principal.caller_id,
            filename=body.filename,
            raw_text=body.text,
            allowed_groups=body.allowed_groups,
        )
        await request.app.state.store.record_audit(
            tenant_id=principal.tenant_id,
            caller_id=principal.caller_id,
            action="ingest",
            resource=f"document/{outcome.document['id']}",
            outcome=outcome.outcome,
            policy_version=POLICY_VERSION,
            request_id=request.state.request_id,
        )
        response.status_code = 201 if outcome.outcome == "created" else 200
        doc = outcome.document
        return IngestionResult(
            outcome=outcome.outcome,
            stages=[
                {"name": s.name, "status": s.status, "duration_ms": s.duration_ms, "detail": s.detail}
                for s in outcome.stages
            ],
            document=DocumentView(
                id=doc["id"],
                filename=doc["filename"],
                allowed_groups=doc["allowed_groups"],
                content_hash=doc["content_hash"],
                chunk_count=doc["chunk_count"],
                embedding_model=doc["embedding_model"],
                created_at=doc["created_at"],
            ),
        )

    @app.get(
        "/api/v1/documents",
        response_model=list[DocumentView],
        tags=["Documents"],
        summary="Documents the caller's groups allow",
    )
    async def list_documents(request: Request, principal: Identity):
        rows = await request.app.state.store.list_visible(principal.tenant_id, scope_for(principal).group_list)
        return [DocumentView(**row) for row in rows]

    @app.get(
        "/api/v1/documents/{document_id}",
        response_model=DocumentDetail,
        tags=["Documents"],
        summary="One document and redacted-free chunk previews, if the caller may read it",
        responses={404: {"model": ErrorResponse, "description": "Missing or not visible (same response)"}},
    )
    async def get_document(document_id: DocumentId, request: Request, principal: Identity):
        scope = scope_for(principal)
        row = await request.app.state.store.get_visible(principal.tenant_id, document_id, scope.group_list)
        if row is None:
            await request.app.state.store.record_audit(
                tenant_id=principal.tenant_id,
                caller_id=principal.caller_id,
                action="read_document",
                resource="document",
                outcome="not_visible",
                policy_version=POLICY_VERSION,
                request_id=request.state.request_id,
            )
            raise DomainError(404, "DOCUMENT_NOT_FOUND", "No readable document with that ID")
        chunks = [
            ChunkPreview(chunk_index=c["chunk_index"], char_count=c["char_count"], preview=preview(c["content"]))
            for c in row["chunks"]
        ]
        return DocumentDetail(
            id=row["id"],
            filename=row["filename"],
            allowed_groups=row["allowed_groups"],
            content_hash=row["content_hash"],
            chunk_count=row["chunk_count"],
            embedding_model=row["embedding_model"],
            created_at=row["created_at"],
            chunks=chunks,
        )

    @app.delete(
        "/api/v1/documents/{document_id}",
        status_code=204,
        tags=["Documents"],
        summary="Delete a visible document and its chunks (steward only)",
        responses={403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    )
    async def delete_document(document_id: DocumentId, request: Request, principal: Identity):
        scope = scope_for(principal)
        if not may_delete(scope):
            access_denials.labels(code="ROLE_REQUIRED").inc()
            raise DomainError(403, "ROLE_REQUIRED", f"Deletion requires one of {sorted(DELETE_ROLES)}")
        deleted = await request.app.state.store.delete_visible(principal.tenant_id, document_id, scope.group_list)
        if not deleted:
            raise DomainError(404, "DOCUMENT_NOT_FOUND", "No deletable document with that ID")
        await request.app.state.store.record_audit(
            tenant_id=principal.tenant_id,
            caller_id=principal.caller_id,
            action="delete",
            resource=f"document/{document_id}",
            outcome="deleted",
            policy_version=POLICY_VERSION,
            request_id=request.state.request_id,
        )
        return Response(status_code=204)

    # ---- retrieval -----------------------------------------------------------------------

    @app.post(
        "/api/v1/search",
        response_model=SearchResponse,
        tags=["Retrieval"],
        summary="Search tool: visible chunks plus a denied count (no denied content)",
    )
    async def search(body: SearchRequest, request: Request, principal: Identity):
        scope = scope_for(principal)
        result = await asyncio.wait_for(
            search_chunks(request.app.state.store, request.app.state.embedder, scope, body.query, body.top_k),
            timeout=request.app.state.settings.embedding_timeout_seconds + 2,
        )
        denied_chunks.observe(result.denied_count)
        hits = [
            ChunkEvidence(
                chunk_id=h["chunk_id"],
                document_id=h["document_id"],
                filename=h["filename"],
                chunk_index=h["chunk_index"],
                score=round(float(h["score"]), 4),
                preview=preview(h["content"]),
                quarantined=looks_like_instruction(h["content"]),
            )
            for h in result.hits
        ]
        return SearchResponse(
            tenant_id=principal.tenant_id,
            groups=scope.group_list,
            enforced_in=result.enforced_in,
            denied_chunk_count=result.denied_count,
            hits=hits,
        )

    # ---- agent runs ----------------------------------------------------------------------

    @app.post(
        "/api/v1/agent/runs",
        response_model=AgentRunView,
        status_code=201,
        tags=["Agent"],
        summary="Run the access-filtered LangGraph agent",
        description=(
            "Runs validate, resolve access, retrieve (filtered in SQL), screen, compose, and verify. Returns 201 for a "
            "new run and 200 with the stored run for a replayed Idempotency-Key. Timeouts and dependency failures are "
            "reported in status and error_code, not as HTTP 500."
        ),
        responses={
            200: {"model": AgentRunView, "description": "Replay of an earlier run with the same key"},
            409: {"model": ErrorResponse},
            429: {"model": ErrorResponse},
        },
    )
    async def create_run(
        body: AgentRunRequest,
        request: Request,
        response: Response,
        principal: Identity,
        idempotency_key: IdempotencyKey,
    ):
        check_identity(body.tenant_id, body.caller_id, principal)
        view, created = await request.app.state.runner.run(
            principal=principal,
            body=body,
            idempotency_key=idempotency_key,
            request_id=request.state.request_id,
        )
        response.status_code = 201 if created else 200
        response.headers["Idempotent-Replayed"] = "false" if created else "true"
        return view

    @app.get(
        "/api/v1/agent/runs",
        response_model=list[RunSummary],
        tags=["Agent"],
        summary="The caller's own recent runs (runs are private to their creator)",
    )
    async def list_runs(request: Request, principal: Identity):
        rows = await request.app.state.store.list_runs(principal.tenant_id, principal.caller_id)
        return [RunSummary(**{**row, "id": row["id"]}) for row in rows]

    @app.get(
        "/api/v1/agent/runs/{run_id}",
        response_model=AgentRunView,
        tags=["Agent"],
        summary="One of the caller's runs, with its trace and citations",
        responses={404: {"model": ErrorResponse}},
    )
    async def get_run(run_id: DocumentId, request: Request, principal: Identity):
        from .agents.runner import to_view

        row = await request.app.state.store.get_run(principal.tenant_id, principal.caller_id, run_id)
        if row is None:
            raise DomainError(404, "RUN_NOT_FOUND", "No run with that ID for this caller")
        return to_view(row)

    @app.get(
        "/api/v1/audit",
        response_model=list[AuditEvent],
        tags=["Audit"],
        summary="Steward-only audit events for the tenant (no document content)",
    )
    async def audit(request: Request, principal: Identity):
        if principal.role != "steward":
            raise DomainError(403, "STEWARD_REQUIRED", "Audit requires a steward identity")
        rows = await request.app.state.store.list_audit(principal.tenant_id)
        return [AuditEvent(**row) for row in rows]

    return app


app = create_app()
