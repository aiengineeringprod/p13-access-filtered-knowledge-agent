# Verification

## Current isolated fixture Compose release

The 2026-12-06 working-tree campaign passed **126 backend, 17 frontend and 1
browser test**, with zero skipped tests. Images, readiness, 11-path OpenAPI,
Swagger and owned-stack cleanup passed. The browser seeded the seven-document
fixture corpus using the existing idempotent seeder, then checked a steward's
cited answer, a reader's insufficient-evidence result without salary disclosure,
filtered documents, audit/learning/API pages, seven-answer grading in each of
four tracks and phone overflow. Eight current README-linked captures are persisted.

The menu/icon crash is fixed with a component regression test. CI exports
steward/contributor/reader credentials only within the steward tenant, preserving
the fixture group labels. The earlier empty-corpus browser failure and its logs
are retained alongside the final report.
[Final report and redacted sibling logs](../../../quality/ci-checks/p13-browser-release/results.json).
Source SHA-256: `4a34389578a2283cd9d16bb44fe055e8bbcec1ceaafaf1887830cd2269f817e7`.
Owned namespace: `ci-p13-a61e2287f0fb`.
Repeat using the README's portable Compose CI command. Credentials are temporary
and example-based; the real `.env` and existing databases/volumes were not changed.
Live Azure, hosted CI, clean-checkout reproduction, collector query, broader
model-quality/load evaluation and independent acceptance remain unverified.

## Historical native verification

The remaining sections describe the original native run, not this campaign.

This file records what was run, what passed, how each PRD acceptance criterion maps to a test, and what was **not** verified. Results are from one local session on macOS (arm64), not from a clean CI runner.

## Environment and deviations

| Item | Used here | Standard or PRD asked for | Why |
| --- | --- | --- | --- |
| Docker Compose | **Not run** | `docker compose up --build -d` as primary path | `timeout 15 docker info` did not return a healthy engine (exit 1). The engine was not restarted. |
| PostgreSQL | Native PostgreSQL 18.7 + pgvector 0.8.7 on `127.0.0.1:55437`, database `p13` and `p13_test` | `pgvector/pgvector:pg16` | pgvector was installed for PG18 on this machine. Same extension and index types. |
| Backend venv | Outside the project (`$SCRATCHPAD/p13venv`), Python 3.11 | Project-local venv | venv creation refuses paths containing `:`. The project path contains `:`. |
| Vitest | Run from a colon-free mirror copy of `frontend/` in the scratchpad | Run in place | The workspace path contains `:`, which breaks Vitest's jsdom suites. |
| Vite build and preview | Run in place | — | Both worked from the colon path; only Vitest was moved. |
| Playwright | Cached Chromium (chromium-1255), `node node_modules/@playwright/test/cli.js` | `node`, not `npx` | As requested. |
| Azure | Not reachable; fixture mode only | Azure embeddings and chat | Live behaviour **not verified**. Adapters are unit-tested against mocked HTTP. |
| API port | 8213 | 8213 | Another process briefly held 8213 during setup and served unrelated routes. The final listener was verified as this project's API (`/openapi.json` title and routes match). |

## Results at a glance

| Suite | Command | Result |
| --- | --- | --- |
| Backend, unit | `pytest tests/unit` | 77 passed |
| Backend, integration (pgvector) | `pytest tests/integration` | 36 passed |
| Backend, adversarial | `pytest tests/adversarial` | 13 passed |
| Backend, all | `TEST_DATABASE_URL=postgresql+asyncpg://p13@127.0.0.1:55437/p13_test pytest -q` | **126 passed, 0 failed** |
| Backend lint | `ruff check app tests` and `ruff format --check` | clean |
| Frontend type check | `tsc --noEmit` | pass |
| Frontend unit | `vitest run` (mirror) | **16 passed, 0 failed** (3 files: logic 9, access panel and trace 3, quiz 4) |
| Frontend build | `npm run build` | pass (JS 277 kB, gzip 87 kB) |
| End-to-end | `playwright test` against the production build and the live API | **1 passed** (two identities, nine pages, mobile width) |
| Scenario regression | `python3 eval/run_scenarios.py` | **7/7 passed, 0 denied-content leaks** (`eval/results.json`) |
| Latency probe | `python3 eval/latency.py --requests 200 --concurrency 8` | 200/200 HTTP 201; p50 49.7 ms, p95 99.8 ms, p99 113.7 ms (`eval/latency.json`) |
| OpenAPI export | `GET /openapi.json` to `api/openapi.json` | 11 paths, 14 operations |
| Screenshots | Playwright | **8 captured** in `docs/screenshots/` |

The latency probe ran with `RUNS_PER_MINUTE=100000`. At the default of 30 per minute per caller, the first attempt returned 173 of 200 requests as 429. That is the limiter working, so the probe was rerun with a declared higher limit, and `eval/latency.json` records the setting.

## PRD acceptance criteria (section 12)

| Criterion | Evidence | Tests |
| --- | --- | --- |
| Setup and execution work from a clean checkout using documented commands | Native run verified from the documented steps. Compose **not** run. | README; `docs/verification.md` (this file) |
| API contracts and configuration are versioned | `api/openapi.json` exported from the running app; `contracts.py` with `extra="forbid"`; `AUTH_KEYS` schema; `/api/v1` routes | `test_openapi_has_summaries_tags_and_examples_for_every_operation`, `test_contracts_and_policy.py` (all) |
| At least 10 positive, negative and boundary cases | Boundary cases on deadline (499/500/20000/20001), top_k (0/1/8/9), group count (0/8/9), size (exact 200 bytes ok, 201 refused), filename length, quota window | `test_run_deadline_boundaries`, `test_top_k_boundaries`, `test_document_submission_rejects_invalid_bodies` (10 parameterised cases), `test_document_submission_accepts_exactly_eight_groups`, `test_filename_and_size_boundaries_return_stable_codes`, `test_quota_is_enforced_within_the_window_and_refused_with_429`, `test_quota_recovers_once_the_window_has_passed` |
| Authorization and tenant isolation tests pass | Cross-tenant, cross-group, no-group, role, identity-spoofing | `test_another_tenant_with_the_same_group_names_sees_nothing_from_this_tenant`, `test_cross_tenant_search_counts_only_its_own_tenant_rows_as_denied`, `test_tenant_isolation_holds_even_with_the_same_group_name_and_content`, `test_hr_secret_never_appears_in_any_response_to_a_non_hr_caller`, `test_visibility_list_and_detail_follow_the_callers_groups`, `test_delete_is_steward_only_and_limited_to_visible_documents`, `test_body_identity_must_match_the_credential`, `test_a_body_cannot_widen_groups_or_switch_tenants`, `test_no_group_caller_sees_no_document_and_no_hit_and_the_run_refuses_to_answer` |
| Timeout, retry and unknown-outcome behaviour demonstrated | Deadline on a slow embedder → `timed_out`; dependency timeout → `failed` with code and no answer; bounded retries (1 + 2 attempts, transient only); lost commit → `UNKNOWN_OUTCOME` then reconciliation | `test_deadline_exceeded_is_reported_as_a_timed_out_run`, `test_dependency_timeout_is_a_failed_run_with_a_stable_code_and_no_answer`, `test_azure_embedder_gives_up_after_bounded_retries_with_a_stable_code`, `test_azure_embedder_retries_transient_status_then_succeeds`, `test_azure_embedder_does_not_retry_a_rejected_request`, `test_unknown_commit_outcome_is_reported_as_such`, `test_unknown_commit_outcome_is_503_and_the_same_key_reconciles`, `test_guard_maps_a_node_timeout_to_deadline_exceeded` |
| Traces and operational metrics are queryable | `/metrics` (steward) with `p13_agent_runs`, node histograms and denied-count histogram; `/api/v1/audit`; OpenTelemetry spans per node | `test_audit_and_metrics_are_steward_only_and_contain_no_document_text`. **Jaeger was not started**, so trace export was not observed end to end. |
| README includes architecture, local run, test, security and troubleshooting | README sections; `docs/architecture.md`; `security/threat-model.md` | Document review |
| Known limitations and deferred production controls documented | README "Known limitations"; threat-model residual risks; ADR "alternatives" | Document review |

## Functional requirements (PRD section 5)

| Requirement | How it is met | Tests |
| --- | --- | --- |
| 1. Validated request with tenant, caller, purpose, correlation | Pydantic models; purpose required; request IDs on every response; `X-Request-ID` | `test_run_request_cannot_carry_groups_or_roles`, `test_missing_idempotency_key_is_a_validation_error_not_a_run` |
| 2. Execute through explicit, versioned contracts | `/api/v1` paths; policy version on each run and audit row | `test_session_reports_groups_and_role_capabilities`, `test_agent_run_answers_with_citations_and_a_full_trace` |
| 3. Validate model-generated or external proposals | Citation markers checked against passages; out-of-range removed; no citation → insufficient evidence | `test_verify_removes_citation_markers_that_do_not_map_to_a_passage`, `test_verify_downgrades_an_answer_with_no_valid_citation`, `test_model_output_cannot_cite_a_passage_that_does_not_exist_or_invent_a_source`, `test_an_answer_that_only_cites_nothing_real_is_downgraded` |
| 4. Deadlines, budgets, retry limits, cancellation | Run deadline (500–20000 ms), per-node checks, bounded embedding retries, per-caller quota. Cancellation is not implemented (see limitations). | `test_a_passed_deadline_times_the_run_out_with_a_stable_code`, `test_run_rate_limit_returns_429_after_the_window_quota` |
| 5. Persist state for idempotency, recovery and audit | `agent_runs_v1` with unique `(tenant, caller, key)`; `audit_events_v1` written in the same transaction | `test_replaying_an_idempotency_key_returns_the_same_run_and_a_changed_request_conflicts`, `test_run_rows_are_scoped_to_their_creator_and_idempotent` |
| 6. Structured result with status, evidence and actionable codes | `AgentRunView` (status, access evidence, retrieved, citations, trace, error_code) | `test_agent_run_answers_with_citations_and_a_full_trace`, `test_search_surfaces_a_dependency_timeout_as_504` |
| 7. Health, readiness and operational metrics | `/health/live`, `/health/ready` (pgvector check), `/metrics` | `test_health_and_authentication_contract`, `test_audit_and_metrics_are_steward_only_and_contain_no_document_text` |
| 8. Deterministic fixtures and replayable scenarios | Fixture embedder and answer model; `fixtures/` corpus; `fixtures/scenarios.json` replayed by `eval/run_scenarios.py` | Scenario run: 7/7 passed, 0 leaks |

## Security and adversarial requirements (PRD section 9)

Each threat-model row names its test. The adversarial suite (`tests/adversarial/test_leakage.py`, 13 tests) covers:

- Cross-tenant access with the same group names.
- Cross-group access, including the same 404 for hidden and missing documents.
- No-group callers (deny by default).
- A non-HR caller across every response type (list, search, run, run list): the HR secret never appears.
- Identity and group spoofing through the body.
- Questions that ask for restricted content.
- Prompt injection in a visible document (quarantined, not obeyed).
- Model output that cites out-of-range or invented sources.
- SQL metacharacters in names and questions.
- Contributor escalation through group grants.

Scenario regression (`fixtures/scenarios.json`, run against the live API): the steward, contributor and reader identities each get the expected answer; no denied document is cited; no denied text appears in any answer; the injected instruction in the vendor note is not followed (its chunk is quarantined).

## Pgvector and retrieval (PRD section 7 and 11)

- Column is `vector(384)`, with HNSW (`vector_cosine_ops`) and GIN indexes (`test_schema_is_a_384_dimension_vector_with_hnsw_and_gin_indexes`).
- Nearest-neighbour plan uses the HNSW index with sequential scans disabled (`test_nearest_neighbour_search_uses_the_hnsw_index`).
- The group predicate is in the WHERE clause, not applied in Python (`test_search_returns_only_chunks_whose_groups_overlap_the_caller`).
- With a selective group, the query still returns top-k visible rows (`test_iterative_scan_still_returns_top_k_visible_rows_under_a_selective_filter`).
- A failed write leaves no partial document (`test_a_failed_write_leaves_no_partial_document`).

## Not verified

1. **Docker Compose**: `docker compose config`, `docker compose up --build -d`, container health, the `tests` and `ui-tests` profiles, and the nginx proxy in a container. Docker did not respond.
2. **Live Azure**: embeddings and chat, managed identity, retries against real throttling, and the content-safety behaviour of the chat deployment.
3. **Azure deployment**: `deploy/azure/main.bicep` was not compiled with `az bicep build` and was not deployed.
4. **Tracing export**: spans are emitted in code, but Jaeger was not running, so no trace was viewed in its UI.
5. **Prometheus scrape**: the metrics endpoint was tested; no Prometheus server was run.
6. **Load beyond one workstation**: the latency probe is one local run of 200 requests at concurrency 8 against one API process. It is not a capacity claim and not a multi-replica test.
7. **Retrieval quality**: the fixture embedder is lexical. No relevance evaluation with human judgements was run.
8. **Cancellation**: no user-initiated cancellation endpoint exists, so it was not tested.
9. **Browsers**: Playwright ran in Chromium only. Safari, Firefox and real devices were not tested.
10. **Backup, restore and migration**: schema creation is idempotent at startup; no migration tooling or restore drill was exercised.
11. **Clean checkout**: the verification ran in the working tree, not from a fresh clone.
