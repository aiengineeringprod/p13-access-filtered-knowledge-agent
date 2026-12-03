import { useEffect, useState } from "react";
import { History, ShieldCheck } from "lucide-react";
import { RunStatusPill, type Api } from "./AgentRun";
import type { AuditEvent, RunSummary, Session } from "./types";

export default function RunsAudit({ api, session, onError }: {
  api: Api; session: Session; onError: (message: string) => void;
}) {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [audit, setAudit] = useState<AuditEvent[]>([]);

  useEffect(() => {
    let disposed = false;
    api<RunSummary[]>("/api/v1/agent/runs").then((rows) => { if (!disposed) setRuns(rows); })
      .catch((failure: unknown) => { if (!disposed) onError(failure instanceof Error ? failure.message : "Runs failed to load"); });
    if (session.role === "steward") {
      api<AuditEvent[]>("/api/v1/audit").then((rows) => { if (!disposed) setAudit(rows); })
        .catch((failure: unknown) => { if (!disposed) onError(failure instanceof Error ? failure.message : "Audit failed to load"); });
    }
    return () => { disposed = true; };
  }, [api, session.role, onError]);

  return <section className="fade-in">
    <div className="page-title"><div><span className="eyebrow">PROJECT 13 / TRACES AND AUDIT</span>
      <h1>Your runs, and the tenant's audit trail.</h1>
      <p>Runs are private to the caller who made them. The audit trail records actions and outcomes, never document text.</p></div>
      <span className="chapter-tag"><History size={14} /> {runs.length} runs</span></div>
    <div className="docs-grid">
      <article className="card docs-table-card">
        <h2>Your recent runs</h2>
        {runs.length === 0 ? <p className="empty">No runs yet. Ask the agent a question first.</p> : <table className="docs-table">
          <thead><tr><th>Question</th><th>Status</th><th>Denied</th><th>Latency</th></tr></thead>
          <tbody>{runs.map((run) => <tr key={run.id}>
            <td>{run.question}<small>{run.purpose}</small></td>
            <td><RunStatusPill status={run.status} />{run.error_code && <small>{run.error_code}</small>}</td>
            <td>{run.denied_chunk_count}</td>
            <td>{run.latency_ms} ms</td>
          </tr>)}</tbody>
        </table>}
      </article>
      <article className="card docs-table-card">
        <h2>Audit events</h2>
        {session.role !== "steward" ? <p className="notice">Audit events are visible to stewards. Your role can see its own runs only.</p>
          : audit.length === 0 ? <p className="empty">No audit events yet.</p> : <table className="docs-table">
          <thead><tr><th>Action</th><th>Caller</th><th>Outcome</th><th>Policy</th></tr></thead>
          <tbody>{audit.map((event) => <tr key={event.id}>
            <td>{event.action}<small>{event.resource}</small></td>
            <td>{event.caller_id}</td>
            <td>{event.outcome}</td>
            <td><ShieldCheck size={13} /> {event.policy_version}</td>
          </tr>)}</tbody>
        </table>}
      </article>
    </div>
  </section>;
}
