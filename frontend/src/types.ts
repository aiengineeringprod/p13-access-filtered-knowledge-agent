export type Role = "reader" | "contributor" | "steward";
export type RunStatus = "answered" | "insufficient_evidence" | "failed" | "timed_out";
export type TraceStatus = "completed" | "failed" | "timed_out" | "skipped";

export interface Session {
  tenant_id: string;
  caller_id: string;
  role: Role;
  groups: string[];
  policy_version: string;
  provider: "fixture" | "azure";
  embedding_model: string;
  embedding_dimension: number;
  answer_model: string;
  can_write: boolean;
  can_delete: boolean;
}

export interface DocumentView {
  id: string;
  filename: string;
  allowed_groups: string[];
  content_hash: string;
  chunk_count: number;
  embedding_model: string;
  created_at: string;
}

export interface ChunkPreview {
  chunk_index: number;
  char_count: number;
  preview: string;
}

export interface DocumentDetail extends DocumentView {
  chunks: ChunkPreview[];
}

export interface StageView {
  name: string;
  status: "completed" | "skipped" | "failed";
  duration_ms: number;
  detail: string;
}

export interface IngestionResult {
  outcome: "created" | "unchanged";
  stages: StageView[];
  document: DocumentView;
}

export interface ChunkEvidence {
  chunk_id: number;
  document_id: string;
  filename: string;
  chunk_index: number;
  score: number;
  preview: string;
  quarantined: boolean;
}

export interface AccessEvidence {
  policy_version: string;
  tenant_id: string;
  caller_id: string;
  groups: string[];
  enforced_in: "sql_where_clause";
  denied_chunk_count: number;
  visible_candidates: number;
}

export interface Citation {
  marker: number;
  chunk_id: number;
  document_id: string;
  filename: string;
}

export interface TraceEvent {
  node: string;
  status: TraceStatus;
  duration_ms: number;
  detail: string;
}

export interface AgentRun {
  run_id: string;
  status: RunStatus;
  error_code: string | null;
  purpose: string;
  question: string;
  answer: string;
  access: AccessEvidence;
  retrieved: ChunkEvidence[];
  citations: Citation[];
  quarantined_count: number;
  trace: TraceEvent[];
  latency_ms: number;
  request_id: string;
  created_at: string;
}

export interface RunSummary {
  id: string;
  status: RunStatus;
  error_code: string | null;
  question: string;
  purpose: string;
  denied_chunk_count: number;
  visible_candidates: number;
  latency_ms: number;
  created_at: string;
}

export interface AuditEvent {
  id: number;
  caller_id: string;
  action: string;
  resource: string;
  outcome: string;
  policy_version: string;
  request_id: string | null;
  created_at: string;
}

export interface ApiOperation {
  path: string;
  method: string;
  summary: string;
}
