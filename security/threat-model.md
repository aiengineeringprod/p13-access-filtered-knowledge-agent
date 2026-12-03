# Threat model: access-filtered knowledge agent

Scope: the API, agent graph, retrieval store and console in this project. Out of scope: the identity provider, the Azure control plane, and the host network. Method: STRIDE over the trust boundaries below.

## Trust boundaries

1. **Client to API.** Untrusted. Credentials are the only identity source.
2. **API to agent graph.** Internal, but the question text and all retrieved text are untrusted content.
3. **Agent to model provider.** External. Passages leave the boundary when the Azure adapter is used.
4. **Agent to database.** Internal. Access is enforced here, in the query.
5. **Ingestion input.** Untrusted: pasted text, filenames and group labels.

## Threats and controls

| Category | Threat | Control | Evidence |
| --- | --- | --- | --- |
| Spoofing | Forged tenant or caller in the body | Body identity must equal the key's identity; otherwise `IDENTITY_MISMATCH` | `test_body_identity_must_match_the_credential`, `test_a_body_cannot_widen_groups_or_switch_tenants` |
| Spoofing | Guessed or leaked API key | Keys of 32+ characters, `hmac.compare_digest`, keys only in `.env` and the compose environment | `Settings.from_env`, `.gitignore` |
| Tampering | Client sets groups to widen access | Groups come only from the key; `extra="forbid"` rejects an unknown field | `test_run_request_cannot_carry_groups_or_roles`, `test_a_body_cannot_widen_groups_or_switch_tenants` |
| Tampering | Model invents a citation or a source | Markers not mapped to a passage are removed; no valid citation → `insufficient_evidence` | `test_model_output_cannot_cite_a_passage_that_does_not_exist_or_invent_a_source` |
| Tampering | SQL injection through names or questions | Parameterised SQL everywhere; filenames restricted by pattern | `test_sql_metacharacters_in_names_and_questions_are_stored_and_matched_as_plain_text` |
| Repudiation | A user denies running a query | Runs and audit events with caller, policy version, request ID and outcome | `test_audit_and_metrics_are_steward_only_and_contain_no_document_text` |
| Information disclosure | Denied chunk text reaches the caller | Predicate in the retrieval WHERE clause; denied rows never selected | `test_hr_secret_never_appears_in_any_response_to_a_non_hr_caller`, `test_search_returns_visible_hits_and_a_count_of_denied_chunks_only` |
| Information disclosure | Existence probing (404 vs 403) | Same 404 body for missing and not-visible documents | `test_a_group_the_caller_lacks_gets_the_same_answer_as_a_missing_document` |
| Information disclosure | Cross-tenant leakage with identical group names | Tenant predicate combined with group predicate; tenant scoped hash uniqueness | `test_another_tenant_with_the_same_group_names_sees_nothing_from_this_tenant`, `test_tenant_isolation_holds_even_with_the_same_group_name_and_content` |
| Information disclosure | Denied content in traces, logs or metrics | Trace details carry counts and codes; unexpected errors are logged by type only | `test_guard_reports_unexpected_errors_by_code_and_never_echoes_the_message` |
| Information disclosure | Run content read by other users in the tenant | Runs listed and fetched by (tenant, caller) | `test_runs_are_private_to_their_creator_even_inside_one_tenant` |
| Denial of service | Expensive runs in a loop | Per-caller quota (429); run deadline; bounded embedding retries | `test_run_rate_limit_returns_429_after_the_window_quota`, `test_deadline_exceeded_is_reported_as_a_timed_out_run` |
| Denial of service | Oversized documents | 256 KB text cap at the contract and in the pipeline; 413 | `test_filename_and_size_boundaries_return_stable_codes` |
| Elevation of privilege | Contributor grants a group it lacks | `may_assign` requires every group to be held; `GROUP_NOT_HELD` | `test_reader_cannot_ingest_and_contributor_cannot_grant_a_group_it_does_not_hold` |
| Elevation of privilege | Reader deletes or ingests | Role gates on write and delete; deletion also needs visibility | `test_delete_is_steward_only_and_limited_to_visible_documents` |
| Elevation of privilege | Prompt injection in a visible document | Screen node quarantines; the model sees only screened passages | `test_instruction_text_inside_a_visible_document_is_quarantined_not_obeyed` |
| Elevation of privilege | Question asks for restricted content | Access comes only from the key; the question cannot add groups | `test_a_question_cannot_widen_access_by_asking_for_restricted_content` |
| Denial of service and integrity | Lost commit, duplicated writes | Unique constraints; `UNKNOWN_OUTCOME` (503) and reconciliation by the same key or content | `test_unknown_commit_outcome_is_503_and_the_same_key_reconciles`, `test_unknown_commit_outcome_is_reported_as_such` |
| Information disclosure | Code Explained reads arbitrary files | Allowlist of named modules; anything else is 404 | `test_code_explained_reads_only_the_allowlist` |

## Untrusted content handling

- Retrieved chunks and their filenames are data. They are quoted in the Azure prompt and never placed in instructions.
- Model output is parsed for citation markers only. Its text is shown, but it cannot change access, groups, tenant or identity.
- The console renders text as text (React escapes by default); no HTML from documents is injected.

## Egress

- Only the embedding and chat endpoints are contacted, and only in `azure` mode. Fixture mode makes no outbound calls.
- Passages are sent to the model provider in `azure` mode. Deployments must have a data-processing agreement that covers this.

## Residual risks

1. **Tenant-scoped denied count.** The count reveals how many chunks in the tenant the caller cannot read. Mitigation option: report counts only among the top-k candidates of an unfiltered pre-ranking, which would read denied rows into the database engine. Accepted for now.
2. **Heuristic injection screening.** Pattern matching can be evaded by paraphrase. The access filter is the control that limits impact; screening is a second layer. A classifier or dedicated guard model is deferred.
3. **Flat group model.** Membership is only as accurate as the key configuration. Group changes take effect on the next key load, not per request, and there is no revocation list.
4. **Stored run answers.** Answers can quote document text, and runs are retained until deletion. No retention job exists.
5. **In-process rate limiter.** Quotas are per replica.
6. **Fixture models.** Lexical matching can cite a passage that is not the best source. Quality is not evaluated here.
7. **Azure path not verified.** Managed identity, TLS and quota behaviour of the live service are not exercised.

## Human intervention paths

- A steward can delete a document (`DELETE /api/v1/documents/{id}`) and this is audited.
- A steward can read the audit trail for the tenant and metrics for the replica.
- An operator rotates keys by editing `AUTH_KEYS` and restarting the API. Old keys stop working at restart.
- A `CONFLICT`, `ACL_CONFLICT` or `ACCESS_POSTCONDITION_FAILED` result is a signal to investigate; none is retried automatically.
