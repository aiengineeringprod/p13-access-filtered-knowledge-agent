import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { FileText, Loader2, Trash2, Upload } from "lucide-react";
import { parseGroups, validateDocument } from "./logic";
import type { Api } from "./AgentRun";
import type { DocumentDetail, DocumentView, IngestionResult, Session } from "./types";

export default function Documents({ api, session, onError, refreshKey, onChanged }: {
  api: Api; session: Session; onError: (message: string) => void; refreshKey: number; onChanged: () => void;
}) {
  const [documents, setDocuments] = useState<DocumentView[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [detail, setDetail] = useState<DocumentDetail | null>(null);
  const [filename, setFilename] = useState("policy-note.md");
  const [groupsText, setGroupsText] = useState(session.groups.join(", "));
  const [text, setText] = useState("");
  const [purpose, setPurpose] = useState("Load a policy note for the knowledge agent");
  const [result, setResult] = useState<IngestionResult | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let disposed = false;
    api<DocumentView[]>("/api/v1/documents").then((rows) => { if (!disposed) setDocuments(rows); })
      .catch((failure: unknown) => { if (!disposed) onError(failure instanceof Error ? failure.message : "Document list failed"); });
    return () => { disposed = true; };
  }, [api, refreshKey, onError]);

  useEffect(() => {
    if (!selectedId) { setDetail(null); return; }
    let disposed = false;
    api<DocumentDetail>(`/api/v1/documents/${selectedId}`).then((row) => { if (!disposed) setDetail(row); })
      .catch((failure: unknown) => { if (!disposed) onError(failure instanceof Error ? failure.message : "Document read failed"); });
    return () => { disposed = true; };
  }, [api, selectedId, onError]);

  const groups = parseGroups(groupsText);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const problem = validateDocument(text, filename, groups, session.groups);
    if (problem) { onError(problem); return; }
    setBusy(true); onError("");
    try {
      const ingested = await api<IngestionResult>("/api/v1/documents", {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ tenant_id: session.tenant_id, caller_id: session.caller_id, purpose, filename, allowed_groups: groups, text }),
      });
      setResult(ingested);
      setSelectedId(ingested.document.id);
      onChanged();
    } catch (failure) {
      onError(failure instanceof Error ? failure.message : "Ingestion failed");
    } finally { setBusy(false); }
  };

  const remove = async (id: string) => {
    try {
      await api<null>(`/api/v1/documents/${id}`, { method: "DELETE" });
      setSelectedId(""); onChanged();
    } catch (failure) { onError(failure instanceof Error ? failure.message : "Delete failed"); }
  };

  const loadFile = async (file: File | undefined) => {
    if (!file) return;
    if (file.size > 256 * 1024) { onError("Files must be 256 KB or smaller."); return; }
    setFilename(file.name);
    setText(await file.text());
  };

  return <section className="fade-in">
    <div className="page-title"><div><span className="eyebrow">PROJECT 13 / GROUP-LABELLED KNOWLEDGE</span>
      <h1>Documents you can see, and labels you may grant.</h1>
      <p>The list is filtered by your groups. You can only label a document with groups you hold, so ingestion never raises readership above your own.</p></div>
      <span className="chapter-tag"><FileText size={14} /> {documents.length} visible</span></div>
    <div className="docs-grid">
      <article className="card docs-table-card">
        <h2>Visible documents</h2>
        {documents.length === 0 ? <p className="empty">Nothing is visible for your groups. Documents labelled with groups you do not hold stay hidden.</p> : <table className="docs-table">
          <thead><tr><th>Document</th><th>Groups</th><th>Chunks</th></tr></thead>
          <tbody>{documents.map((doc) => <tr key={doc.id} className={doc.id === selectedId ? "selected-row" : ""}>
            <td><button className="link-button" onClick={() => setSelectedId(doc.id)}>{doc.filename}</button></td>
            <td>{doc.allowed_groups.map((group) => <span className="chip" key={group}>{group}</span>)}</td>
            <td>{doc.chunk_count}</td>
          </tr>)}</tbody>
        </table>}
        {detail && <div className="detail-panel">
          <div className="card-heading"><div><span className="eyebrow">DOCUMENT</span><h2>{detail.filename}</h2></div>
            {session.can_delete && <button className="secondary danger" onClick={() => { void remove(detail.id); }}><Trash2 size={14} /> Delete</button>}</div>
          <p className="muted">{detail.chunk_count} chunks · {detail.embedding_model} · hash {detail.content_hash.slice(0, 12)}</p>
          <ul className="chunk-list">{detail.chunks.map((chunk) => <li key={chunk.chunk_index}>
            <small>chunk {chunk.chunk_index} · {chunk.char_count} characters</small><p>{chunk.preview}</p></li>)}</ul>
        </div>}
      </article>
      <form className="card ingest-form" onSubmit={(event) => { void submit(event); }}>
        <div className="card-heading"><div><span className="eyebrow">INGEST</span><h2>Paste or load a note</h2></div><Upload size={20} className="teal" /></div>
        {!session.can_write && <div className="notice">Your role ({session.role}) can read but not ingest. A contributor or steward key is needed.</div>}
        <label>Filename<input aria-label="Filename" value={filename} onChange={(event) => setFilename(event.target.value)} required /></label>
        <label>Allowed groups (comma separated)<input aria-label="Allowed groups" value={groupsText} onChange={(event) => setGroupsText(event.target.value)} required /></label>
        <div className="group-chips" aria-label="Groups you hold">
          {session.groups.map((group) => <button type="button" key={group} className="chip chip-button"
            onClick={() => setGroupsText(parseGroups([...groups, group].join(",")).join(", "))}>+ {group}</button>)}
        </div>
        <label>Purpose<input aria-label="Purpose" value={purpose} onChange={(event) => setPurpose(event.target.value)} required minLength={5} /></label>
        <label>Load a .txt or .md file<input aria-label="Document file" type="file" accept=".txt,.md" onChange={(event) => { void loadFile(event.target.files?.[0]); }} /></label>
        <label>Document text<textarea aria-label="Document text" rows={8} value={text} onChange={(event) => setText(event.target.value)} /></label>
        <button className="primary" disabled={busy || !session.can_write}>{busy ? <><Loader2 size={15} className="spin" /> Ingesting</> : "Ingest document"}</button>
        {result && <div className="stage-list" aria-label="Ingestion stages">
          <p><strong>{result.outcome === "created" ? "Created" : "Unchanged"}</strong>: {result.document.filename} for {result.document.allowed_groups.join(", ")}</p>
          <ol>{result.stages.map((stage) => <li key={stage.name} data-stage={stage.name} data-status={stage.status}>
            <strong>{stage.name}</strong> {stage.status} <small>{stage.detail}</small></li>)}</ol>
        </div>}
      </form>
    </div>
  </section>;
}
