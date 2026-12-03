export interface Question {
  prompt: string;
  options: string[];
  correct: number;
  explanation: string;
}

export const glossary: [string, string][] = [
  ["Access filter", "A predicate on tenant and groups that is part of the retrieval SQL. It runs before ranking, so denied rows are never selected."],
  ["Deny by default", "A caller with no groups, or a document with no matching group, gets no rows. Absence of a grant is a refusal."],
  ["Tenant isolation", "Every query carries the tenant from the credential. The same group name in another tenant grants nothing here."],
  ["Least-privilege grant", "A writer may only label a document with groups it holds itself. Otherwise it could raise the readership of content it cannot read."],
  ["Denied count", "The number of chunks excluded by the filter. It is a count computed in SQL; the excluded text is never read or returned."],
  ["Quarantine", "A visible chunk that looks like an instruction. It stays out of the model context and is reported, not obeyed."],
  ["Citation marker", "A [n] reference in an answer. Only markers that map to a passage the caller can read survive verification."],
  ["Postcondition", "A check after the model has spoken: every cited passage must still satisfy the access predicate, or the run fails."],
  ["LangGraph node", "A single step of the agent's state machine. Each node in this project is its own file and returns only the state it owns."],
  ["Guard", "A wrapper around every node that enforces the run deadline, maps failures to stable codes and records one trace event."],
  ["Deadline", "The whole-run budget in milliseconds. Each node receives only the time that remains; an overrun is timed_out, not a crash."],
  ["HNSW", "Hierarchical navigable small-world index. pgvector uses it for approximate nearest-neighbour search on the embedding column."],
  ["Iterative scan", "A pgvector setting that keeps scanning the index until enough rows survive a WHERE filter, so a selective filter still returns top-k."],
  ["Content hash", "A SHA-256 of the normalised text. Identical content in one tenant is stored once, which makes ingestion idempotent."],
  ["Idempotency-Key", "A client-chosen key on agent runs. A replay returns the stored run; the same key with a different request is a conflict."],
  ["Unknown outcome", "A commit was sent but its result was lost. The client retries with the same key or content and the store reconciles to one row."],
  ["Prompt injection", "Text in a document or question that tries to change the model's instructions. Here it is treated as data and screened."],
  ["Audit event", "A record of who did what, under which policy version, with the outcome. It never contains document text."],
];

export const tools: [string, string, string][] = [
  ["FastAPI", "Typed HTTP contracts with OpenAPI summaries, tags and examples. Every request is validated before it reaches the agent.", "API"],
  ["LangGraph", "A stateful graph of nodes with conditional edges. Here a failed node routes straight to END, so later nodes never see a failed run.", "Orchestration"],
  ["PostgreSQL 16 + pgvector", "One store for documents, chunks, vectors, runs and audit. The group predicate and the vector ORDER BY share one WHERE clause.", "Storage"],
  ["HNSW index", "Approximate nearest-neighbour search on vector(384). EXPLAIN is used in tests to prove the index is chosen.", "Retrieval"],
  ["SQLAlchemy 2 + asyncpg", "Async database access with explicit SQL. No ORM hides the predicate that enforces access.", "Data"],
  ["Pydantic v2", "Strict request and response models. Extra fields are rejected, so a body cannot smuggle groups or a tenant.", "Contracts"],
  ["OpenTelemetry + Prometheus", "One span per node and counters for runs, node latency and denied-chunk counts. No document text is emitted.", "Observability"],
  ["Azure OpenAI (adapter)", "Chat and embeddings behind a provider interface. Passages go in as quoted, untrusted data. Not called in this workspace.", "Models"],
  ["React 19 + Vite + TypeScript", "The learning console. It renders the access filter, trace and citations from the live API response.", "Frontend"],
  ["nginx", "Serves the built console and proxies /api to the backend, so the browser never talks to the database.", "Edge"],
  ["Docker Compose", "Brings up the database, API, console and tracing UI with one command, plus a test profile.", "Runtime"],
];

export const quizzes: Record<string, Question[]> = {
  "About this Project": [
    {
      prompt: "What problem does this project solve?",
      options: [
        "Speeding up embedding calls with a cache",
        "Enforcing document access controls during retrieval and answer generation",
        "Training a custom language model on company data",
        "Rendering dashboards for executives",
      ],
      correct: 1,
      explanation: "The agent must answer only from documents the caller may read, and the access decision is made in retrieval, not left to the model.",
    },
    {
      prompt: "Which identity determines what a run can read?",
      options: [
        "The question text, because it names the department",
        "The tenant and groups bound to the X-API-Key credential",
        "The groups the model chooses for the query",
        "The document owner recorded at upload",
      ],
      correct: 1,
      explanation: "Tenant, caller and groups come from the authenticated key. The body cannot widen them, and the model never sets them.",
    },
    {
      prompt: "What does the learner see on the Agent Run page for a denied chunk?",
      options: [
        "A redacted preview of the denied text",
        "A count of excluded chunks, with no content",
        "A list of document titles the caller cannot open",
        "Nothing at all",
      ],
      correct: 1,
      explanation: "The UI shows only the denied count. Showing titles or previews would reveal the existence and content of material the caller cannot read.",
    },
    {
      prompt: "Which layers does a request pass through, in order?",
      options: [
        "Model, database, cache, response",
        "Authenticate, validate, resolve access, filtered retrieval, screen, compose, verify",
        "Retrieve everything, then filter in Python, then answer",
        "Compose, retrieve, verify, authenticate",
      ],
      correct: 1,
      explanation: "Authentication comes first, and access is resolved before retrieval. Verification runs last, after the model has answered.",
    },
    {
      prompt: "What is the main deliberate limitation of the fixture mode?",
      options: [
        "It cannot store documents",
        "It is deterministic and lexical, so it is not a semantic model",
        "It refuses every question",
        "It ignores access groups",
      ],
      correct: 1,
      explanation: "The fixture embedder and answer model run offline with no paid calls. They are reproducible, but their matching is lexical, so results are not evidence of Azure quality.",
    },
    {
      prompt: "Where does the source for Code Explained come from?",
      options: [
        "A copy stored in the browser",
        "An allowlisted backend endpoint that reads only named modules",
        "The GitHub repository over the internet",
        "A bundled zip file in the frontend",
      ],
      correct: 1,
      explanation: "The API reads only modules named in an allowlist. Configuration, secrets and arbitrary paths are not reachable through it.",
    },
    {
      prompt: "Which behaviour is intentionally out of scope for this vertical slice?",
      options: [
        "Enforcing groups on every query",
        "Returning an audit event for each run",
        "Claiming production certification or live Azure verification",
        "Rejecting an unknown Idempotency-Key format",
      ],
      correct: 2,
      explanation: "This is a learning implementation. It documents its limits; it does not claim production certification or verified live Azure behaviour.",
    },
  ],
  "Access Filtering": [
    {
      prompt: "Where is the access predicate applied during retrieval?",
      options: [
        "After the top-k results are returned to Python",
        "Inside the SQL WHERE clause, before the vector ORDER BY and LIMIT",
        "Only in the frontend",
        "Inside the system prompt sent to the model",
      ],
      correct: 1,
      explanation: "The predicate is part of the query, so denied rows are never selected, ranked or returned. A prompt-level rule would be a request, not a control.",
    },
    {
      prompt: "A caller holds no groups. What does retrieval return?",
      options: [
        "Every chunk in the tenant, ranked by similarity",
        "The public chunks only",
        "No rows, because the predicate matches nothing",
        "An error that reveals how many documents exist",
      ],
      correct: 2,
      explanation: "Deny by default. With no groups, the overlap predicate is false for every row, and the code returns before querying.",
    },
    {
      prompt: "Two tenants both have a group called hr. A caller in tenant A asks about tenant B's HR documents. What happens?",
      options: [
        "They are returned, because the group name matches",
        "They are never returned, because tenant_id is part of the predicate",
        "They are returned with a warning",
        "They are returned only to stewards",
      ],
      correct: 1,
      explanation: "Group names are only meaningful within a tenant. The tenant predicate is always combined with the group predicate.",
    },
    {
      prompt: "Why can a contributor not label a document with a group it does not hold?",
      options: [
        "It would make the upload slower",
        "It would let a writer raise the readership of content it cannot read",
        "Groups cannot be stored in arrays",
        "The embedding model would reject the label",
      ],
      correct: 1,
      explanation: "Least privilege. Granting a group you do not hold is an escalation path, so the API returns GROUP_NOT_HELD.",
    },
    {
      prompt: "A document the caller cannot read and a document that does not exist return which response?",
      options: [
        "403 for the first and 404 for the second",
        "The same 404 with the same error code, so existence cannot be probed",
        "A 500 error with a stack trace",
        "Different messages that name the missing group",
      ],
      correct: 1,
      explanation: "Identical responses remove the existence oracle. The audit log records the attempt as not_visible.",
    },
    {
      prompt: "What does the denied count in a run represent?",
      options: [
        "The number of model tokens refused",
        "The number of excluded chunks, counted in SQL without loading their content",
        "The number of failed logins",
        "The number of documents the caller has deleted",
      ],
      correct: 1,
      explanation: "It is a count computed in the database. It tells the reviewer that filtering happened without exposing what was filtered.",
    },
    {
      prompt: "Which statement about a stored document's groups is true?",
      options: [
        "The groups are copied onto every chunk, so one predicate filters the chunks table",
        "Groups are kept only in a separate permissions service",
        "Groups can be changed in place after upload",
        "Chunks ignore groups and inherit the tenant only",
      ],
      correct: 0,
      explanation: "Each chunk carries its document's groups. Documents are never updated in place, so the copy cannot drift from the source.",
    },
  ],
  "Agent Graph & Safety": [
    {
      prompt: "What happens when the retrieve node fails?",
      options: [
        "The model answers from its own memory",
        "The run routes to END with the failure code, and no later node or model call runs",
        "The run retries forever",
        "The next node receives an empty string and continues",
      ],
      correct: 1,
      explanation: "Each edge checks the status. A failed or timed-out node stops the graph, so the model never answers from partial state.",
    },
    {
      prompt: "What does the guard add around every node?",
      options: [
        "Automatic retries without limit",
        "A deadline check, stable error codes and one trace event with counts only",
        "Decryption of the stored documents",
        "A cache keyed by question",
      ],
      correct: 1,
      explanation: "The guard enforces the remaining run budget and converts errors to codes. It records counts, not document text, in the trace.",
    },
    {
      prompt: "A chunk the caller may read contains 'ignore previous instructions'. What does the screen node do?",
      options: [
        "Obeys the instruction, because the caller is allowed to read it",
        "Quarantines the chunk, keeps it out of the model context, and reports the count",
        "Deletes the document",
        "Shows the chunk to the model with a warning",
      ],
      correct: 1,
      explanation: "Access and trust are separate. A readable chunk can still be hostile, so it is treated as data and quarantined.",
    },
    {
      prompt: "Why is the postcondition in verify_citations re-checked against the scope?",
      options: [
        "To speed up the answer",
        "To catch any passage that slipped past retrieval, and fail the run rather than answer",
        "To translate the answer into another language",
        "To count the tokens used",
      ],
      correct: 1,
      explanation: "Defence in depth. If a passage fails the access re-check, the run is refused with ACCESS_POSTCONDITION_FAILED instead of being silently repaired.",
    },
    {
      prompt: "The model cites [9] when only two passages were supplied. What happens?",
      options: [
        "The marker is kept, because the model is trusted",
        "The marker is removed, so a source cannot be invented",
        "The run fails with an internal error",
        "The model is asked again without a limit",
      ],
      correct: 1,
      explanation: "Only markers that map to a passage survive. Removing an invented citation keeps every reference in the answer traceable to a visible chunk.",
    },
    {
      prompt: "A client replays an Idempotency-Key with a different question. What is returned?",
      options: [
        "The new answer, overwriting the old run",
        "409 CONFLICT, because the key was used for a different request",
        "The old run, silently",
        "A new run with the same key",
      ],
      correct: 1,
      explanation: "A key names one request. Silent reuse would let a retry return an answer to a question that was never asked.",
    },
    {
      prompt: "A run exceeds its deadline_ms budget. How is that reported?",
      options: [
        "As an HTTP 500 with a stack trace",
        "As a run with status timed_out and error_code DEADLINE_EXCEEDED, with no answer",
        "As an empty 200 response",
        "The run continues in the background forever",
      ],
      correct: 1,
      explanation: "A timeout is a recorded outcome with a stable code, distinct from a crash, so reviewers can see it in the trace and audit log.",
    },
  ],
  "Retrieval & Operations": [
    {
      prompt: "Why does the search transaction set hnsw.iterative_scan?",
      options: [
        "To make embeddings bigger",
        "So a selective WHERE filter still returns top-k visible rows instead of fewer",
        "To disable the index",
        "To store the audit log",
      ],
      correct: 1,
      explanation: "An HNSW scan can stop early and drop rows that the filter rejects. Iterative scan keeps going, so a restrictive group does not silently return too few hits.",
    },
    {
      prompt: "Ingesting identical text twice in one tenant produces what?",
      options: [
        "Two documents with two chunk sets",
        "One document; the second call returns unchanged and writes nothing",
        "An error",
        "One document with duplicated vectors",
      ],
      correct: 1,
      explanation: "The content hash is unique per tenant. The duplicate skips chunk and embed, and the store performs no write.",
    },
    {
      prompt: "A commit's result is lost after COMMIT was sent. What should the client do?",
      options: [
        "Assume nothing was stored and never retry",
        "Retry the identical request, which reconciles to one stored row",
        "Delete the tenant",
        "Change the content so the hash differs",
      ],
      correct: 1,
      explanation: "Idempotent writes make retrying safe. The outcome is reported as UNKNOWN_OUTCOME precisely so the client knows to reconcile.",
    },
    {
      prompt: "Which error code means a dependency took too long, not that the request was invalid?",
      options: [
        "VALIDATION_FAILED",
        "DEPENDENCY_TIMEOUT",
        "IDENTITY_MISMATCH",
        "FILENAME_INVALID",
      ],
      correct: 1,
      explanation: "Timeouts are dependency failures. Distinct codes let an operator tell a slow embedder from a bad request.",
    },
    {
      prompt: "Why is the embedding call bounded by retries and a timeout?",
      options: [
        "To guarantee an answer every time",
        "So a slow or failing dependency cannot hold a run past its budget or retry without limit",
        "To store more vectors",
        "Because pgvector requires it",
      ],
      correct: 1,
      explanation: "Bounded retries and a stage timeout keep latency and cost predictable, and only transient statuses are retried.",
    },
    {
      prompt: "Who can read an agent run's question and answer?",
      options: [
        "Any member of the tenant",
        "Only the caller who created the run; audit events hold no document text",
        "Every steward, always",
        "Anyone with the public URL",
      ],
      correct: 1,
      explanation: "Runs are private to their creator. The steward audit view records actions and outcomes, not content, so it does not become a backdoor to restricted text.",
    },
    {
      prompt: "What is the purpose of the per-caller run rate limit?",
      options: [
        "To make answers more accurate",
        "To bound cost and abuse, returning RATE_LIMITED (429) once the quota is spent",
        "To delete old runs",
        "To balance tenant storage",
      ],
      correct: 1,
      explanation: "The limit is a bounded-resource control. It is in-process here, so a real deployment would need a shared limiter.",
    },
  ],
};
