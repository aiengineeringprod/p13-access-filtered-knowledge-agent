import { describe, expect, it } from "vitest";
import {
  denialSummary, orderedTrace, outcomeLine, parseGroups, splitAnswer, validateDocument, validateGroups, FILENAME_PATTERN,
} from "./logic";
import type { AgentRun } from "./types";

const baseRun: AgentRun = {
  run_id: "00000000-0000-4000-8000-000000000001", status: "answered", error_code: null, purpose: "purpose text",
  question: "q?", answer: "Leave accrues [1].", access: {
    policy_version: "access-policy/2026-12-01", tenant_id: "t", caller_id: "c", groups: ["all-staff"],
    enforced_in: "sql_where_clause", denied_chunk_count: 3, visible_candidates: 2,
  },
  retrieved: [], citations: [{ marker: 1, chunk_id: 7, document_id: "d", filename: "leave.md" }],
  quarantined_count: 0, trace: [{ node: "retrieve_chunks", status: "completed", duration_ms: 4, detail: "visible=2" }],
  latency_ms: 12, request_id: "r", created_at: "2026-12-03T00:00:00Z",
};

describe("group parsing and grant checks", () => {
  it("de-duplicates, sorts and drops empty items", () => {
    expect(parseGroups(" hr , all-staff,, hr ")).toEqual(["all-staff", "hr"]);
  });

  it("refuses an empty grant and a group the caller does not hold", () => {
    expect(validateGroups([], ["hr"])).toMatch(/at least one group/);
    expect(validateGroups(["finance"], ["hr", "all-staff"])).toMatch(/Not held: finance/);
  });

  it("accepts groups the caller holds and enforces the lowercase pattern and the eight-group cap", () => {
    expect(validateGroups(["hr"], ["hr", "all-staff"])).toBeNull();
    expect(validateGroups(["HR"], ["HR"])).toMatch(/lowercase/);
    expect(validateGroups(Array.from({ length: 9 }, (_, i) => `g${i}`), Array.from({ length: 9 }, (_, i) => `g${i}`))).toMatch(/at most 8/);
  });
});

describe("document validation", () => {
  it("requires text, a supported filename and held groups", () => {
    expect(validateDocument("  ", "a.md", ["hr"], ["hr"])).toMatch(/Paste some text/);
    expect(validateDocument("x", "run.exe", ["hr"], ["hr"])).toMatch(/\.txt or \.md/);
    expect(validateDocument("x", "a.md", ["hr"], ["all-staff"])).toMatch(/Not held/);
    expect(validateDocument("x", "a.md", ["hr"], ["hr"])).toBeNull();
  });

  it("filename pattern rejects path segments", () => {
    expect(FILENAME_PATTERN.test("../secret.md")).toBe(false);
    expect(FILENAME_PATTERN.test("leave policy.md")).toBe(true);
  });
});

describe("run presentation", () => {
  it("describes a denied count without any content", () => {
    expect(denialSummary(baseRun)).toBe("3 chunks excluded by the access filter. Their content was never loaded.");
    expect(denialSummary({ ...baseRun, access: { ...baseRun.access, denied_chunk_count: 1 } })).toMatch(/^1 chunk excluded/);
    expect(denialSummary({ ...baseRun, access: { ...baseRun.access, denied_chunk_count: 0 } })).toMatch(/No chunks were excluded/);
  });

  it("orders the trace by graph order and marks unreached nodes as skipped", () => {
    const trace = orderedTrace(baseRun.trace);
    expect(trace.map((event) => event.node)).toEqual([
      "validate_request", "resolve_access", "retrieve_chunks", "screen_context", "compose_answer", "verify_citations",
    ]);
    expect(trace[0].status).toBe("skipped");
    expect(trace[2].status).toBe("completed");
  });

  it("splits an answer into text and citation markers", () => {
    expect(splitAnswer("A [1] and B [2].")).toEqual([
      { text: "A " }, { text: "[1]", marker: 1 }, { text: " and B " }, { text: "[2]", marker: 2 }, { text: "." },
    ]);
    expect(splitAnswer("no markers")).toEqual([{ text: "no markers" }]);
  });

  it("explains each terminal outcome without implying an answer that was not given", () => {
    expect(outcomeLine(baseRun)).toMatch(/1 citation/);
    expect(outcomeLine({ ...baseRun, status: "insufficient_evidence", answer: "" })).toMatch(/none was given/);
    expect(outcomeLine({ ...baseRun, status: "timed_out", error_code: "DEADLINE_EXCEEDED" })).toMatch(/Deadline exceeded/);
    expect(outcomeLine({ ...baseRun, status: "failed", error_code: "DEPENDENCY_TIMEOUT" })).toMatch(/DEPENDENCY_TIMEOUT/);
  });
});
