import { useState } from "react";
import type { FormEvent } from "react";
import { Bot, CheckCircle2, CircleSlash, Loader2, Lock, ShieldCheck, XCircle } from "lucide-react";
import { denialSummary, formatScore, NODE_LABELS, orderedTrace, outcomeLine, splitAnswer, statusLabel } from "./logic";
import type { AgentRun, Session, TraceStatus } from "./types";

export type Api = <T>(path: string, init?: RequestInit) => Promise<T>;

const TRACE_ICON: Record<TraceStatus, typeof CheckCircle2> = {
  completed: CheckCircle2,
  failed: XCircle,
  timed_out: XCircle,
  skipped: CircleSlash,
};

export function RunStatusPill({ status }: { status: string }) {
  return <span className={`status status-${status}`}><span />{statusLabel(status)}</span>;
}

/** The access filter, shown as the caller's groups and the denied count. The denied content is not part of the response. */
export function AccessPanel({ run }: { run: AgentRun }) {
  return <article className="card access-panel" aria-label="Access filter applied to this run">
    <div className="card-heading"><div><span className="eyebrow">ACCESS FILTER</span><h2>Applied before retrieval</h2></div>
      <Lock size={20} className="teal" /></div>
    <dl className="facts">
      <div><dt>Tenant</dt><dd>{run.access.tenant_id}</dd></div>
      <div><dt>Caller</dt><dd>{run.access.caller_id}</dd></div>
      <div><dt>Enforced in</dt><dd>SQL WHERE clause, before ranking</dd></div>
      <div><dt>Policy</dt><dd>{run.access.policy_version}</dd></div>
    </dl>
    <div className="group-chips" aria-label="Groups bound to this run">
      {run.access.groups.length === 0 ? <span className="chip chip-none">no groups: deny by default</span>
        : run.access.groups.map((group) => <span className="chip" key={group}>{group}</span>)}
    </div>
    <div className="denied-count" data-testid="denied-count">
      <CircleSlash size={18} /><strong>{run.access.denied_chunk_count}</strong>
      <span>{denialSummary(run)}</span>
    </div>
  </article>;
}

export function TracePanel({ run }: { run: AgentRun }) {
  return <article className="card trace-panel" aria-label="Agent trace">
    <div className="card-heading"><div><span className="eyebrow">LANGGRAPH TRACE</span><h2>Each node, in order</h2></div>
      <Bot size={20} className="teal" /></div>
    <ol className="trace-list">
      {orderedTrace(run.trace).map((event) => {
        const Icon = TRACE_ICON[event.status];
        return <li key={event.node} className={`trace-row trace-${event.status}`} data-node={event.node} data-status={event.status}>
          <Icon size={16} />
          <div><strong>{NODE_LABELS[event.node] ?? event.node}</strong>
            <small>{event.status === "skipped" ? "not reached" : `${event.duration_ms} ms`}{event.detail ? ` · ${event.detail}` : ""}</small></div>
        </li>;
      })}
    </ol>
  </article>;
}

export function EvidencePanel({ run }: { run: AgentRun }) {
  return <article className="card evidence-panel" aria-label="Retrieved chunks">
    <div className="card-heading"><div><span className="eyebrow">RETRIEVED CHUNKS</span><h2>Visible candidates</h2></div>
      <ShieldCheck size={20} className="teal" /></div>
    {run.retrieved.length === 0 ? <p className="empty">No visible chunk matched. Nothing was passed to the model.</p> : <ul className="chunk-list">
      {run.retrieved.map((chunk) => <li key={chunk.chunk_id} className={chunk.quarantined ? "quarantined" : ""}>
        <div><strong>{chunk.filename}</strong> <small>chunk {chunk.chunk_index} · score {formatScore(chunk.score)}</small></div>
        {chunk.quarantined && <span className="chip chip-warn">quarantined: instruction-like, not obeyed</span>}
        <p>{chunk.preview}</p>
      </li>)}
    </ul>}
  </article>;
}

export function AnswerPanel({ run }: { run: AgentRun }) {
  return <article className="card answer-panel" aria-label="Answer and citations">
    <div className="card-heading"><div><span className="eyebrow">ANSWER</span><h2>{outcomeLine(run)}</h2></div></div>
    {run.answer ? <p className="answer-text">{splitAnswer(run.answer).map((part, index) => part.marker
      ? <a key={index} className="citation" href={`#citation-${part.marker}`}>{part.text}</a>
      : <span key={index}>{part.text}</span>)}</p>
      : <p className="empty">No answer. The run is recorded with its trace and access evidence.</p>}
    {run.citations.length > 0 && <ol className="citation-list">
      {run.citations.map((citation) => <li key={citation.chunk_id} id={`citation-${citation.marker}`}>
        <strong>[{citation.marker}]</strong> {citation.filename} <small>chunk {citation.chunk_id}</small></li>)}
    </ol>}
  </article>;
}

export default function AgentRunPage({ api, session, onError }: {
  api: Api; session: Session; onError: (message: string) => void;
}) {
  const [question, setQuestion] = useState("How is annual leave accrued?");
  const [purpose, setPurpose] = useState("Answer an employee question from visible policy");
  const [topK, setTopK] = useState(4);
  const [deadline, setDeadline] = useState(8000);
  const [busy, setBusy] = useState(false);
  const [run, setRun] = useState<AgentRun | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (question.trim().length < 3) { onError("Ask a question of at least three characters."); return; }
    setBusy(true);
    onError("");
    try {
      const result = await api<AgentRun>("/api/v1/agent/runs", {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({
          tenant_id: session.tenant_id, caller_id: session.caller_id, purpose, question,
          top_k: topK, deadline_ms: deadline,
        }),
      });
      setRun(result);
    } catch (failure) {
      onError(failure instanceof Error ? failure.message : "Agent run failed");
    } finally {
      setBusy(false);
    }
  };

  return <section className="fade-in">
    <div className="page-title"><div><span className="eyebrow">PROJECT 13 / ACCESS-FILTERED AGENT</span>
      <h1>Ask the agent. See what it was allowed to read.</h1>
      <p>Each run shows the access filter, the nodes it passed through, the chunks it could see, the count it could not, and the citations it returned.</p></div>
      <span className="chapter-tag"><Lock size={14} /> {session.role} · {session.groups.length} groups</span></div>
    <form className="card ask-form" onSubmit={(event) => { void submit(event); }}>
      <label htmlFor="question">Question</label>
      <textarea id="question" aria-label="Question" value={question} onChange={(event) => setQuestion(event.target.value)} rows={2} maxLength={500} required />
      <div className="form-row">
        <label>Purpose<input aria-label="Purpose" value={purpose} onChange={(event) => setPurpose(event.target.value)} minLength={5} maxLength={200} required /></label>
        <label>Top k<input aria-label="Top k" type="number" min={1} max={8} value={topK} onChange={(event) => setTopK(Number(event.target.value))} /></label>
        <label>Deadline (ms)<input aria-label="Deadline in milliseconds" type="number" min={500} max={20000} step={500} value={deadline} onChange={(event) => setDeadline(Number(event.target.value))} /></label>
      </div>
      <button className="primary" disabled={busy}>{busy ? <><Loader2 size={15} className="spin" /> Running</> : "Run agent"}</button>
    </form>
    {!run && <div className="empty-state card"><Bot size={34} className="teal" /><h2>No run yet</h2>
      <p>Run a question as the signed-in caller. The reader key sees fewer documents than the steward key, and the denied count shows the difference.</p></div>}
    {run && <>
      <div className="run-header card">
        <RunStatusPill status={run.status} />
        <span>{outcomeLine(run)}</span>
        <small>run {run.run_id.slice(0, 8)} · {run.latency_ms} ms · request {run.request_id.slice(0, 8)}</small>
      </div>
      <div className="run-grid">
        <AccessPanel run={run} />
        <TracePanel run={run} />
        <EvidencePanel run={run} />
        <AnswerPanel run={run} />
      </div>
    </>}
  </section>;
}
