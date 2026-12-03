// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { AccessPanel, TracePanel } from "./AgentRun";
import type { AgentRun } from "./types";

afterEach(cleanup);

const run = (overrides: Partial<AgentRun["access"]> = {}): AgentRun => ({
  run_id: "r1", status: "insufficient_evidence", error_code: null, purpose: "purpose text", question: "q?", answer: "",
  access: {
    policy_version: "access-policy/2026-12-01", tenant_id: "northwind-lab", caller_id: "cara.contractor",
    groups: ["all-staff"], enforced_in: "sql_where_clause", denied_chunk_count: 4, visible_candidates: 0, ...overrides,
  },
  retrieved: [], citations: [], quarantined_count: 0,
  trace: [{ node: "retrieve_chunks", status: "completed", duration_ms: 3, detail: "visible=0 denied_count=4" }],
  latency_ms: 9, request_id: "req", created_at: "2026-12-03T00:00:00Z",
});

test("the access panel shows the denied count, the groups and where the filter ran, and no denied content", () => {
  render(<AccessPanel run={run()} />);
  const panel = screen.getByLabelText("Access filter applied to this run");
  expect(within(panel).getByTestId("denied-count").textContent).toContain("4");
  expect(within(panel).getByText("SQL WHERE clause, before ranking")).toBeTruthy();
  expect(within(panel).getByText("all-staff")).toBeTruthy();
  expect(panel.textContent).not.toMatch(/salary|band|disciplin/i);
});

test("a caller with no groups is told the policy denies by default", () => {
  render(<AccessPanel run={run({ groups: [], denied_chunk_count: 7 })} />);
  expect(screen.getByText("no groups: deny by default")).toBeTruthy();
  expect(screen.getByTestId("denied-count").textContent).toContain("7");
});

test("the trace lists every node in order, including nodes that were not reached", () => {
  render(<TracePanel run={run()} />);
  const rows = screen.getAllByRole("listitem");
  expect(rows).toHaveLength(6);
  expect(rows[2].getAttribute("data-status")).toBe("completed");
  expect(rows[5].getAttribute("data-status")).toBe("skipped");
});
