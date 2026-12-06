# P13 · Access-Filtered Knowledge Agent

Run the whole system with Docker Compose, then load the fixture corpus and ask the agent a question as three different people.

```sh
cp .env.example .env                 # then replace every placeholder (openssl rand -hex 32)
docker compose up --build -d         # db, api, ui and tracing; ui waits for api to be healthy
docker compose ps                    # wait until db and api show "healthy"
set -a; . ./.env; set +a             # the eval scripts read the keys from the environment
python3 eval/seed_fixtures.py --base-url http://127.0.0.1:5213
python3 eval/run_scenarios.py --base-url http://127.0.0.1:5213
```

Then open **http://127.0.0.1:5213** and connect with `P13_STEWARD_KEY`, `P13_CONTRIBUTOR_KEY` or `P13_READER_KEY`.
Each key resolves to a tenant, a role and a group list in `compose.yaml`. Swagger is under **API Explorer**, and the raw spec is at `/openapi.json` through the UI.

> The original build ran natively while Docker was unavailable. Current isolated fixture
> Compose/browser results are recorded in [verification](docs/verification.md).

Tests in containers: `docker compose --profile test run --rm tests` (backend) and `docker compose --profile test run --rm ui-tests` (frontend).

## What it does

An employee asks a question. Before any text is ranked, the system decides which chunks that employee may read, and it decides in the database query rather than in the prompt. The agent answers only from visible passages, cites them, and reports how many chunks it could not see, without showing what they say.

- **Identity** comes from the `X-API-Key` credential only: tenant, caller, role and groups. A request body can repeat the tenant and caller, but a mismatch is refused. It cannot add groups.
- **Access** is `tenant_id = :tenant AND allowed_groups && :groups` inside the retrieval `WHERE`, before the vector `ORDER BY`. A caller with no groups sees nothing.
- **Agent** is a LangGraph graph: validate → resolve access → retrieve (filtered) → screen → compose → verify. Each node is its own file, runs under a deadline, and writes one trace event.
- **Checks outside the model:** instruction-like chunks are quarantined; citation markers that do not map to a passage are removed; each cited passage is re-checked against the caller's groups before the answer is returned.
- **Operations:** runs are idempotent by `Idempotency-Key`; timeouts and dependency failures are reported as run status with stable codes; audit events and Prometheus metrics record outcomes without document text.

## Screenshots

| View | What it shows |
| --- | --- |
| [Agent run, steward](docs/screenshots/agent-run-steward.png) | Full answer with citation chips, access filter and trace |
| [Agent run, reader](docs/screenshots/agent-run-reader.png) | The same kind of question from a narrower group: the denied count, no answer, quarantined chunk |
| [Documents, reader](docs/screenshots/documents-reader.png) | Only the documents the reader's groups allow |
| [Runs and audit](docs/screenshots/runs-and-audit.png) | The caller's own runs and the tenant audit trail (steward) |
| [About this project](docs/screenshots/knowledge-base.png) | Access funnel and agent-graph infographics |
| [API Explorer](docs/screenshots/api-explorer.png) | Operations loaded from the live OpenAPI spec |
| [Check My Understanding](docs/screenshots/understanding.png) | Four tracks, seven questions each |
| [Mobile](docs/screenshots/mobile.png) | 390 px width, no horizontal scroll |

## Architecture in one picture

```mermaid
flowchart LR
  U[Browser] --> N[nginx UI :5213]
  N -->|/api| A[FastAPI API]
  A --> G[LangGraph agent]
  G --> R[retrieve tool]
  R -->|tenant + groups in WHERE| P[(PostgreSQL + pgvector)]
  A --> P
  A -. spans .-> J[Jaeger]
```

More detail, including the node-by-node flow and the data model, is in [docs/architecture.md](docs/architecture.md).

## Layout

```text
backend/app/access/policy.py        the access predicate and least-privilege grant rules
backend/app/ingestion/store.py      enforcement in SQL, idempotent commits, runs and audit
backend/app/tools/search_chunks.py  the only retrieval route for the agent
backend/app/agents/graph.py         LangGraph wiring; guard.py wraps every node
backend/app/agents/nodes/*.py       one file per node (six nodes)
backend/tests/{unit,integration,adversarial}/   126 backend tests
frontend/src/                       React console; Knowledge Base, quiz, Agent Run, Documents
fixtures/                           seven documents with group labels, scenario dataset
eval/                               seed, scenario regression, latency probe (stdlib only)
```

## Local run without Docker

Requires Python 3.11+, Node 22, PostgreSQL 16+ with pgvector. Create a scratch virtualenv outside the project path (venvs cannot live under a path that contains `:`).

```sh
# backend (from backend/)
python3.11 -m venv "$HOME/p13venv" && "$HOME/p13venv/bin/pip" install -e '.[test]'
export DATABASE_URL=postgresql+asyncpg://p13:...@127.0.0.1:55437/p13
export AUTH_KEYS='{"<steward key>":{"tenant_id":"northwind-lab","caller_id":"ana.hr","role":"steward","groups":["hr","all-staff"]}}'
"$HOME/p13venv/bin/uvicorn" app.main:app --host 127.0.0.1 --port 8213

# frontend (from frontend/)
npm ci && npm run build && node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 5213
```

## Tests

The browser suite seeds the seven-document corpus with `eval/seed_fixtures.py`
before checking answers. It requires Python 3 and the steward, contributor and
reader process credentials. Portable CI supplies temporary credentials; browser
tests never read the real `.env`.

```sh
cd backend && TEST_DATABASE_URL=postgresql+asyncpg://p13:...@127.0.0.1:55437/p13_test pytest -q
cd frontend && npx tsc --noEmit && npm test && npm run build
```

Integration and adversarial tests need `TEST_DATABASE_URL` pointing at a database whose name starts with `p13_test`. They refuse any other name. Frontend Vitest must run from a path without `:`; see the verification notes.

## Security

- Deny by default. No groups means no rows. A document labelled with no group is not readable by anyone.
- Least privilege on writes: a writer can grant only groups it holds (`GROUP_NOT_HELD`).
- Same error for "missing" and "not visible" (404 `DOCUMENT_NOT_FOUND`), so existence cannot be probed. Non-visible attempts are audited.
- Denied content is never loaded, returned, traced or logged. Responses carry counts only.
- Secrets are read from the environment. `.env` is gitignored, and only `.env.example` is committed.
- Threat model and residual risks: [security/threat-model.md](security/threat-model.md).

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `401 AUTHENTICATION_REQUIRED` | Missing or unknown `X-API-Key`. Check the key matches `.env` and `compose.yaml`. |
| `403 GROUP_NOT_HELD` on ingest | You tried to label a document with a group your key does not hold. Use the writer that holds it (the seeder chooses one for you). |
| `403 IDENTITY_MISMATCH` | The body's `tenant_id` or `caller_id` differs from the key. Remove the override. |
| Run is `insufficient_evidence` | No visible passage supports the question. That is correct behaviour; check the denied count. |
| `429 RATE_LIMITED` | More than `RUNS_PER_MINUTE` runs in a minute for one caller (default 30). |
| Run `failed` with `DEPENDENCY_TIMEOUT` | The embedder exceeded its stage deadline. Check the embedding endpoint; no answer is produced. |
| `503 UNKNOWN_OUTCOME` | The commit result was lost. Retry with the same `Idempotency-Key` (runs) or the same content (documents); the store reconciles to one row. |
| `/health/ready` returns 503 | pgvector is not installed in the database. Use the `pgvector/pgvector:pg16` image or `CREATE EXTENSION vector`. |
| Port 8213 or 5213 in use | Another local service holds the port. Stop it or change the mapping. |
| Vitest fails with jsdom errors under a path containing `:` | Run it from a colon-free copy of `frontend/`. |

## Known limitations and deferred controls

- The fixture embedder is lexical, not semantic, and the fixture answer model is extractive. Retrieval quality claims need Azure embeddings and an evaluation set with human judgements.
- Azure OpenAI was **not** called. The adapters are implemented and unit-tested against mocked HTTP only.
- Groups are a flat label model. No group inheritance, no per-user ACL sync from an identity provider, no row-level expiry.
- No PII redaction stage (P11 has one). Run questions and answers are stored and retained until a steward deletes the document; no retention policy job exists.
- The rate limiter is in-process, so it is per replica. The denied count is tenant-scoped, which reveals the number of inaccessible chunks but not their content.
- Single API replica. No circuit breaker. Retries exist only inside the embedder.
- No MCP server and no A2A agent card: this slice is a single service with an HTTP tool.
- The Azure Bicep template is a template only; it was not compiled or deployed.
- Compose was not executed in this workspace (see the verification status above).

See [docs/ADR](docs/ADR) for the decisions behind these choices and [docs/verification.md](docs/verification.md) for the evidence and the not-verified list.

<!-- COMPOSE_CI:START -->
## Portable Compose CI

The [Compose CI workflow](.github/workflows/compose-ci.yml) runs on pull requests,
pushes to `main`/`master`, and manual dispatch. It builds images, executes backend
and frontend tests, starts a fresh fixture stack, and checks readiness, OpenAPI
and Swagger through the UI proxy.
This project also runs Playwright scenarios; install frontend dependencies and Chromium before running locally.

Run the same checks from this project directory:

```bash
python3 .github/scripts/compose_ci.py --project-id p13 --browser
```

CI generates temporary credentials from `.env.example`; it does not read or
overwrite your `.env`. It removes only its own temporary Compose stack and volumes.
Safe summaries, redacted logs and available browser screenshots are written to
`ci-artifacts/` (git-ignored). No Azure credentials or paid model calls are required.

Workflow presence/configuration validation is not a hosted CI success claim,
live Azure verification or production certification.
<!-- COMPOSE_CI:END -->
