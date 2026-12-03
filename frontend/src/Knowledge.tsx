import { useEffect, useState } from "react";
import { ArrowRight, BookOpen, CheckCircle2, Code2, Layers, ShieldCheck } from "lucide-react";
import { glossary, tools } from "./knowledge-data";
import { NODE_LABELS, NODE_ORDER } from "./logic";

export const CODE_TABS: [string, string][] = [
  ["policy", "Access policy: deny by default, scope from the principal"],
  ["store", "Enforcement: the SQL predicate, counts and idempotent commits"],
  ["search_tool", "Tool: the only route from the agent to stored content"],
  ["graph", "LangGraph wiring and early exit on failure"],
  ["guard", "Node guard: deadline, codes and one trace event per node"],
  ["validate", "Node 1: request validation"],
  ["resolve", "Node 2: resolve access from the credential"],
  ["retrieve", "Node 3: filtered retrieval through the tool"],
  ["screen", "Node 4: quarantine instruction-like text"],
  ["compose", "Node 5: answer from screened passages only"],
  ["verify", "Node 6: postcondition and citation checks"],
  ["runner", "Run orchestration, idempotent replay and persistence"],
  ["pipeline", "Ingestion stages: load, chunk, embed, store"],
  ["api", "HTTP routes, identity checks and roles"],
];

/** True when the OS asks for reduced motion. SMIL animations ignore CSS, so they are not rendered at all. */
export function usePrefersReducedMotion(): boolean {
  const query = "(prefers-reduced-motion: reduce)";
  const [reduced, setReduced] = useState(() => typeof window !== "undefined" && window.matchMedia?.(query).matches === true);
  useEffect(() => {
    if (!window.matchMedia) return;
    const media = window.matchMedia(query);
    const onChange = () => setReduced(media.matches);
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, []);
  return reduced;
}

/** Inline SVG: the access filter as a funnel. Denied rows leave the flow and only a count is shown. */
export function AccessFunnelInfographic() {
  const reduced = usePrefersReducedMotion();
  const steps = ["All chunks", "Tenant match", "Group overlap", "Ranked", "Top-k returned"];
  return <figure className="infographic" aria-label="Access funnel: tenant and group predicates run before ranking">
    <svg viewBox="0 0 900 230" role="img" aria-labelledby="funnel-title" className={reduced ? "no-motion" : ""}>
      <title id="funnel-title">Access filter runs before ranking</title>
      {steps.map((label, index) => {
        const x = 10 + index * 178;
        return <g key={label} className="infographic-node">
          <rect x={x} y={40} width={150} height={60} rx={12} className={index === 2 ? "gate-box" : ""} />
          <text x={x + 75} y={66} textAnchor="middle">{label}</text>
          <text x={x + 75} y={86} textAnchor="middle" className="infographic-caption">
            {["every row in the store", "same tenant only", "SQL WHERE", "nearest first", "only visible rows"][index]}</text>
          {index < steps.length - 1 && <line x1={x + 150} y1={70} x2={x + 178} y2={70} className="infographic-link" />}
        </g>;
      })}
      <rect x={300} y={150} width={300} height={44} rx={10} className="denied-box" />
      <text x={450} y={177} textAnchor="middle" className="infographic-caption">
        Denied rows: counted in SQL, content never loaded</text>
      <line x1={400} y1={100} x2={400} y2={150} className="denied-link" />
      {!reduced && <circle r={6} className="infographic-dot"><animateMotion dur="5s" repeatCount="indefinite"
        path="M 85 70 L 813 70" /></circle>}
      <text x={450} y={220} textAnchor="middle" className="infographic-caption">
        The predicate is part of the WHERE clause. Nothing is ranked and then filtered in Python.</text>
    </svg>
  </figure>;
}

/** Inline SVG: the six-node agent graph. A failure exits to END; a pulse travels the success path. */
export function AgentGraphInfographic() {
  const reduced = usePrefersReducedMotion();
  return <figure className="infographic agent-graph" data-motion={reduced ? "off" : "on"}
    aria-label="Agent graph: six nodes, with failures routed to END">
    <svg viewBox="0 0 900 220" role="img" aria-labelledby="graph-title">
      <title id="graph-title">Six-node LangGraph run with failure exit</title>
      {NODE_ORDER.map((node, index) => {
        const x = 8 + index * 150;
        return <g key={node} className="infographic-node" style={{ animationDelay: `${index * 0.2}s` }}>
          <rect x={x} y={40} width={128} height={70} rx={12} className="graph-node" />
          <text x={x + 64} y={70} textAnchor="middle" className="graph-label">{NODE_LABELS[node].split(" (")[0]}</text>
          <text x={x + 64} y={90} textAnchor="middle" className="infographic-caption">{`step ${index + 1}`}</text>
          {index < NODE_ORDER.length - 1 && <line x1={x + 128} y1={75} x2={x + 150} y2={75} className="infographic-link flow-link" />}
        </g>;
      })}
      <rect x={330} y={150} width={240} height={34} rx={10} className="end-box" />
      <text x={450} y={172} textAnchor="middle" className="infographic-caption">END: failed or timed_out</text>
      <line x1={450} y1={110} x2={450} y2={150} className="denied-link" />
      <text x={450} y={206} textAnchor="middle" className="infographic-caption">
        Every node runs inside the guard: deadline, stable error code, one trace event.</text>
    </svg>
  </figure>;
}

export function Architecture() {
  return <div className="architecture" aria-label="Authenticate, resolve access, filter retrieval, verify">
    {[["01", "Authenticate", "Tenant, caller and groups from the key"], ["02", "Resolve access", "Scope built, never from the body"],
      ["03", "Filter & retrieve", "Predicate in SQL before ranking"], ["04", "Answer & verify", "Citations re-checked"]].map(
      ([number, title, caption], index) => <div className="arch-pair" key={number}>
        <div className={`arch-node node-${index}`}><span>{number}</span><strong>{title}</strong><small>{caption}</small></div>
        {index < 3 && <ArrowRight className="flow-arrow" size={18} />}
      </div>)}
  </div>;
}

export default function Knowledge({ page, module, setModule, source }: {
  page: string; module: string; setModule: (module: string) => void; source: string;
}) {
  return <section className="fade-in">
    <div className="section-heading"><span className="eyebrow">KNOWLEDGE BASE / P13</span>
      <h1>{page}</h1><p>Access control inside retrieval, the agent graph that enforces it, and what this slice does not cover.</p></div>
    {page === "About this Project" && <>
      <article className="hero knowledge-hero"><div><span className="pill">THEME / RAG SECURITY</span>
        <h2>Filter before ranking.<br />Deny by default.</h2>
        <p>An agent answers from documents the caller may read. The tenant and groups come from the credential, the
          predicate runs in the retrieval SQL, and every citation is re-checked before the answer is returned.</p></div>
        <ShieldCheck size={100} strokeWidth={1} /></article>
      <AccessFunnelInfographic />
      <div className="knowledge-grid">
        <article className="card"><BookOpen className="teal" /><h2>Why the query, not the prompt</h2>
          <p>A prompt that says "only use HR documents" is a request to the model. A WHERE clause is a control: a denied row cannot be cited, summarised or leaked because it is never selected.</p></article>
        <article className="card"><Layers className="teal" /><h2>Counts, not content</h2>
          <p>The run reports how many chunks were excluded. That tells a reviewer filtering happened, and the excluded text never reaches Python, the model or the browser.</p></article>
        <article className="card"><ShieldCheck className="teal" /><h2>Instructions are data</h2>
          <p>A readable chunk can still say "ignore previous instructions". Such chunks are quarantined and kept out of the model context, and the answer is checked for citations it cannot support.</p></article>
        <article className="card"><CheckCircle2 className="teal" /><h2>Honest limits</h2>
          <p>Fixture embeddings are lexical, not semantic. Azure was not called. The group model is flat, with no inheritance or per-user ACL sync. The denied count is tenant-scoped.</p></article>
      </div>
      <AgentGraphInfographic />
      <Architecture />
      <div className="card lifecycle">
        <h2>One run, step by step</h2>
        <ol>{NODE_ORDER.map((node) => <li key={node}><strong>{NODE_LABELS[node]}</strong></li>)}</ol>
      </div>
    </>}
    {page === "Term Glossary" && <div className="glossary-grid">{glossary.map(([term, definition], index) =>
      <article className="card" key={term}><span className="term-number">{String(index + 1).padStart(2, "0")}</span>
        <h2>{term}</h2><p>{definition}</p></article>)}</div>}
    {page === "Tools & Frameworks" && <div className="tools-grid">{tools.map(([name, description, tag]) =>
      <article className="card tool-card" key={name}><span className="tag">{tag}</span><Layers size={24} className="teal" />
        <h2>{name}</h2><p>{description}</p></article>)}</div>}
    {page === "Code Explained" && <>
      <div className="card code-intro"><Code2 className="teal" /><div><h2>Read the code that is actually running</h2>
        <p>These are allowlisted backend source files, read from the API. Configuration and keys are never exposed.</p></div></div>
      <div className="tabs" role="tablist">{CODE_TABS.map(([name]) =>
        <button key={name} className={module === name ? "selected" : ""} onClick={() => setModule(name)}>{name}.py</button>)}</div>
      <div className="code-caption">{CODE_TABS.find(([name]) => name === module)?.[1]}</div>
      <pre className="source-code"><code>{source || "Connect to the API to load source."}</code></pre>
    </>}
  </section>;
}
