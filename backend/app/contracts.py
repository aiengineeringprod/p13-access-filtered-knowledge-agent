"""Versioned API and domain contracts. Extra fields are rejected everywhere.

Identity (tenant, caller, role, groups) comes only from the API key. Request bodies may
repeat tenant_id and caller_id, but they must match the credential or the request is refused.
"""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

TENANT_PATTERN = r"^[A-Za-z0-9._-]+$"
GROUP_PATTERN = r"^[a-z0-9][a-z0-9._-]{0,39}$"
MAX_TEXT_CHARS = 256 * 1024
MAX_GROUPS_PER_DOCUMENT = 8

Role = Literal["reader", "contributor", "steward"]


class RunStatus(StrEnum):
    ANSWERED = "answered"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    FAILED = "failed"
    TIMED_OUT = "timed_out"


class DomainError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class PipelineFailure(Exception):
    """A stage failed with a stable, actionable code. Never carries document content."""

    def __init__(self, code: str, message: str, status: str = "failed"):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


class Principal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: str = Field(min_length=1, max_length=80, pattern=TENANT_PATTERN)
    caller_id: str = Field(min_length=1, max_length=80, pattern=TENANT_PATTERN)
    role: Role
    groups: list[str] = Field(default_factory=list, max_length=32)

    @field_validator("groups")
    @classmethod
    def valid_groups(cls, value: list[str]) -> list[str]:
        import re

        for group in value:
            if not re.fullmatch(GROUP_PATTERN, group):
                raise ValueError("group names are lowercase, 1-40 characters")
        return sorted(set(value))


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody
    request_id: str


class DocumentSubmission(BaseModel):
    """Paste-in document. Only groups the caller already holds can be assigned (least privilege)."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "tenant_id": "northwind-lab",
                    "caller_id": "ana.hr",
                    "purpose": "Load the leave policy for the HR knowledge agent",
                    "filename": "leave-policy.md",
                    "allowed_groups": ["all-staff"],
                    "text": "# Leave policy\n\nEmployees accrue 1.5 days of annual leave per month.",
                }
            ]
        },
    )
    tenant_id: str = Field(min_length=1, max_length=80, pattern=TENANT_PATTERN)
    caller_id: str = Field(min_length=1, max_length=80, pattern=TENANT_PATTERN)
    purpose: str = Field(min_length=5, max_length=200, description="Why this content is ingested.")
    filename: str = Field(default="pasted-note.md", min_length=1, max_length=255)
    allowed_groups: list[str] = Field(
        min_length=1, max_length=MAX_GROUPS_PER_DOCUMENT, description="Groups that may read this document."
    )
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    request_id: str | None = Field(default=None, max_length=64)

    @field_validator("allowed_groups")
    @classmethod
    def valid_groups(cls, value: list[str]) -> list[str]:
        import re

        for group in value:
            if not re.fullmatch(GROUP_PATTERN, group):
                raise ValueError("group names are lowercase, 1-40 characters")
        return sorted(set(value))

    @field_validator("text")
    @classmethod
    def no_nul(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("NUL characters are not accepted")
        return value


class DocumentView(BaseModel):
    id: str
    filename: str
    allowed_groups: list[str]
    content_hash: str
    chunk_count: int
    embedding_model: str
    created_at: datetime


class ChunkPreview(BaseModel):
    chunk_index: int
    char_count: int
    preview: str = Field(description="First 160 characters of the chunk.")


class DocumentDetail(DocumentView):
    chunks: list[ChunkPreview]


class StageView(BaseModel):
    name: str
    status: Literal["completed", "skipped", "failed"]
    duration_ms: int
    detail: str = ""


class IngestionResult(BaseModel):
    outcome: Literal["created", "unchanged"]
    stages: list[StageView]
    document: DocumentView


class SearchRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"query": "How is annual leave accrued?", "top_k": 3}]},
    )
    query: str = Field(min_length=3, max_length=500)
    top_k: int = Field(default=4, ge=1, le=8)


class ChunkEvidence(BaseModel):
    chunk_id: int
    document_id: str
    filename: str
    chunk_index: int
    score: float = Field(description="Cosine similarity, 1 is identical direction.")
    preview: str
    quarantined: bool = Field(
        description="True when the text looked like an instruction and was excluded from answering."
    )


class SearchResponse(BaseModel):
    tenant_id: str
    groups: list[str]
    enforced_in: Literal["sql_where_clause"]
    denied_chunk_count: int = Field(description="Count only. Denied content is never read or returned.")
    hits: list[ChunkEvidence]


class AgentRunRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "tenant_id": "northwind-lab",
                    "caller_id": "ana.hr",
                    "purpose": "Answer a leave question for an employee",
                    "question": "How is annual leave accrued?",
                    "top_k": 4,
                    "deadline_ms": 8000,
                }
            ]
        },
    )
    tenant_id: str = Field(min_length=1, max_length=80, pattern=TENANT_PATTERN)
    caller_id: str = Field(min_length=1, max_length=80, pattern=TENANT_PATTERN)
    purpose: str = Field(min_length=5, max_length=200)
    question: str = Field(min_length=3, max_length=500)
    top_k: int = Field(default=4, ge=1, le=8)
    deadline_ms: int = Field(default=8000, ge=500, le=20000, description="Whole-run deadline in milliseconds.")


class AccessEvidence(BaseModel):
    policy_version: str
    tenant_id: str
    caller_id: str
    groups: list[str]
    enforced_in: Literal["sql_where_clause"]
    denied_chunk_count: int
    visible_candidates: int


class Citation(BaseModel):
    marker: int
    chunk_id: int
    document_id: str
    filename: str


class TraceEvent(BaseModel):
    node: str
    status: Literal["completed", "failed", "timed_out", "skipped"]
    duration_ms: int
    detail: str = Field(default="", description="Counts and codes only. Never document text.")


class AgentRunView(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "run_id": "0d1f3c2a-8f0e-4a51-9a7e-3b9c2f1d7e10",
                    "status": "answered",
                    "question": "How is annual leave accrued?",
                    "answer": "Employees accrue 1.5 days of annual leave per month of service [1].",
                    "access": {
                        "policy_version": "access-policy/2026-12-01",
                        "tenant_id": "northwind-lab",
                        "caller_id": "ana.hr",
                        "groups": ["all-staff", "hr"],
                        "enforced_in": "sql_where_clause",
                        "denied_chunk_count": 3,
                        "visible_candidates": 4,
                    },
                    "retrieved": [],
                    "citations": [],
                    "trace": [],
                }
            ]
        }
    )
    run_id: str
    status: RunStatus
    error_code: str | None = None
    purpose: str
    question: str
    answer: str
    access: AccessEvidence
    retrieved: list[ChunkEvidence]
    citations: list[Citation]
    quarantined_count: int
    trace: list[TraceEvent]
    latency_ms: int
    request_id: str
    created_at: datetime


class AuditEvent(BaseModel):
    id: int
    caller_id: str
    action: str
    resource: str
    outcome: str
    policy_version: str
    request_id: str | None
    created_at: datetime


class RunSummary(BaseModel):
    id: str
    status: RunStatus
    error_code: str | None
    purpose: str
    question: str
    denied_chunk_count: int
    visible_candidates: int
    latency_ms: int
    created_at: datetime


STATUS_HTTP: dict[str, int] = {
    "DOCUMENT_TOO_LARGE": 413,
    "DOCUMENT_INVALID": 422,
    "FILENAME_INVALID": 422,
    "QUESTION_INVALID": 422,
    "ACL_CONFLICT": 409,
    "UNKNOWN_OUTCOME": 503,
    "STORE_UNAVAILABLE": 503,
    "DEPENDENCY_UNAVAILABLE": 503,
    "DEPENDENCY_TIMEOUT": 504,
    "EMBEDDING_REJECTED": 502,
    "EMBEDDING_CONTRACT_VIOLATION": 502,
    "ACCESS_POSTCONDITION_FAILED": 500,
}


def http_status_for(code: str) -> int:
    return STATUS_HTTP.get(code, 500)
