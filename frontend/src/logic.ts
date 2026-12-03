import type { AgentRun, TraceEvent } from "./types";

/** Graph order as wired in backend/app/agents/graph.py. */
export const NODE_ORDER = [
  "validate_request",
  "resolve_access",
  "retrieve_chunks",
  "screen_context",
  "compose_answer",
  "verify_citations",
] as const;

export const NODE_LABELS: Record<string, string> = {
  validate_request: "Validate request",
  resolve_access: "Resolve access",
  retrieve_chunks: "Retrieve (filter in SQL)",
  screen_context: "Screen context",
  compose_answer: "Compose answer",
  verify_citations: "Verify citations",
};

export const GROUP_PATTERN = /^[a-z0-9][a-z0-9._-]{0,39}$/;
export const MAX_GROUPS = 8;
export const MAX_TEXT_CHARS = 262144;
export const FILENAME_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._ -]{0,199}\.(txt|md)$/;

export const isTerminal = (status: string) => ["answered", "insufficient_evidence", "failed", "timed_out"].includes(status);

export const statusLabel = (status: string) => status.replaceAll("_", " ");

/** Comma-separated group input to a de-duplicated, sorted list. Empty items are dropped. */
export function parseGroups(input: string): string[] {
  return [...new Set(input.split(",").map((part) => part.trim()).filter(Boolean))].sort();
}

/** Least privilege in the UI mirrors the API: a caller can only grant groups it holds. */
export function validateGroups(groups: string[], held: string[]): string | null {
  if (groups.length === 0) return "Choose at least one group that may read this document.";
  if (groups.length > MAX_GROUPS) return `Use at most ${MAX_GROUPS} groups.`;
  const bad = groups.find((group) => !GROUP_PATTERN.test(group));
  if (bad) return `Group "${bad}" must be lowercase letters, digits, dots or dashes.`;
  const notHeld = groups.filter((group) => !held.includes(group));
  if (notHeld.length > 0) return `You can only grant groups you hold. Not held: ${notHeld.join(", ")}.`;
  return null;
}

export function validateDocument(text: string, filename: string, groups: string[], held: string[]): string | null {
  if (!text.trim()) return "Paste some text before ingesting.";
  if (text.length > MAX_TEXT_CHARS) return `Text must be ${MAX_TEXT_CHARS} characters or fewer.`;
  if (!FILENAME_PATTERN.test(filename)) return "Filename must end in .txt or .md and contain only letters, digits, dots, dashes or spaces.";
  return validateGroups(groups, held);
}

/** Counts only. The denied content is never fetched, so there is nothing else to describe. */
export function denialSummary(run: AgentRun): string {
  const count = run.access.denied_chunk_count;
  if (count === 0) return "No chunks were excluded for this caller.";
  return `${count} chunk${count === 1 ? "" : "s"} excluded by the access filter. Their content was never loaded.`;
}

/** Trace rows in graph order. A node that never ran (an earlier failure) is shown as skipped. */
export function orderedTrace(trace: TraceEvent[]): TraceEvent[] {
  return NODE_ORDER.map((node) => trace.find((event) => event.node === node) ?? {
    node, status: "skipped" as const, duration_ms: 0, detail: "not reached",
  });
}

/** Splits an answer into text and [n] citation markers so each marker can be shown as a chip. */
export function splitAnswer(answer: string): Array<{ text: string; marker?: number }> {
  const parts: Array<{ text: string; marker?: number }> = [];
  const pattern = /\[(\d{1,2})\]/g;
  let last = 0;
  for (const match of answer.matchAll(pattern)) {
    const index = match.index ?? 0;
    if (index > last) parts.push({ text: answer.slice(last, index) });
    parts.push({ text: match[0], marker: Number(match[1]) });
    last = index + match[0].length;
  }
  if (last < answer.length) parts.push({ text: answer.slice(last) });
  return parts;
}

export function formatScore(score: number): string {
  return score.toFixed(3);
}

export function outcomeLine(run: AgentRun): string {
  if (run.status === "answered") return `Answered with ${run.citations.length} citation${run.citations.length === 1 ? "" : "s"}.`;
  if (run.status === "insufficient_evidence") return "No visible passage supports an answer, so none was given.";
  if (run.status === "timed_out") return `Deadline exceeded (${run.error_code ?? "DEADLINE_EXCEEDED"}). No answer was produced.`;
  return `Run failed: ${run.error_code ?? "unknown"}. No answer was produced.`;
}
