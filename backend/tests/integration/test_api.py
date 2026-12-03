"""API contracts over a real pgvector database: authentication, roles, groups, idempotency, deadlines.

Requires TEST_DATABASE_URL pointing at an isolated database named p13_test*.
"""

from app.ingestion.embed import FixtureEmbedder
from app.ingestion.store import CommitOutcomeUnknown
from tests.helpers import (
    CALLER_OF,
    HR_SECRET,
    K_CONTRIB,
    K_HR_READER,
    K_READER,
    K_STEWARD,
    BrokenEmbedder,
    SlowEmbedder,
    hdr,
    running_app,
)

LEAVE = "Employees accrue 1.5 days of annual leave per month of service. Carry-over is limited to five days."
EXPENSES = "Expense claims above 25 dollars need a receipt. Finance reviews claims weekly."


def doc_body(tenant, key, text, groups, filename="policy.md"):
    return {
        "tenant_id": tenant,
        "caller_id": CALLER_OF[key],
        "purpose": "Load a policy document",
        "filename": filename,
        "allowed_groups": groups,
        "text": text,
    }


def run_body(tenant, key, question, **extra):
    return {
        "tenant_id": tenant,
        "caller_id": CALLER_OF[key],
        "purpose": "Answer an employee question",
        "question": question,
        **extra,
    }


async def seed(http, tenant):
    """Leave policy for all-staff, a salary document for hr only, expenses for finance."""
    leave = await http.post(
        "/api/v1/documents", json=doc_body(tenant, K_STEWARD, LEAVE, ["all-staff"], "leave.md"), headers=hdr(K_STEWARD)
    )
    salary = await http.post(
        "/api/v1/documents",
        json=doc_body(tenant, K_STEWARD, f"Executive salary band: {HR_SECRET}.", ["hr"], "salary.md"),
        headers=hdr(K_STEWARD),
    )
    expenses = await http.post(
        "/api/v1/documents",
        json=doc_body(tenant, K_CONTRIB, EXPENSES, ["finance", "all-staff"], "expenses.md"),
        headers=hdr(K_CONTRIB),
    )
    assert leave.status_code == 201 and salary.status_code == 201 and expenses.status_code == 201
    return leave.json()["document"]["id"], salary.json()["document"]["id"], expenses.json()["document"]["id"]


async def test_health_and_authentication_contract():
    async with running_app() as (http, _, _, _):
        assert (await http.get("/health/live")).json()["status"] == "alive"
        assert (await http.get("/health/ready")).status_code == 200
        denied = await http.get("/api/v1/documents")
        assert denied.status_code == 401 and denied.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"
        assert "request_id" in denied.json()
        wrong = await http.get("/api/v1/documents", headers={"X-API-Key": "x" * 40})
        assert wrong.status_code == 401


async def test_session_reports_groups_and_role_capabilities():
    async with running_app() as (http, _, tenant, _):
        steward = (await http.get("/api/v1/session", headers=hdr(K_STEWARD))).json()
        reader = (await http.get("/api/v1/session", headers=hdr(K_READER))).json()
        assert steward["groups"] == ["all-staff", "hr"] and steward["can_delete"] is True
        assert reader["groups"] == ["all-staff"] and reader["can_write"] is False
        assert reader["tenant_id"] == tenant and reader["policy_version"].startswith("access-policy/")


async def test_ingestion_creates_then_is_unchanged_and_reports_stages():
    async with running_app() as (http, _, tenant, _):
        first = await http.post(
            "/api/v1/documents", json=doc_body(tenant, K_STEWARD, LEAVE, ["all-staff"]), headers=hdr(K_STEWARD)
        )
        assert first.status_code == 201
        body = first.json()
        assert body["outcome"] == "created" and body["document"]["allowed_groups"] == ["all-staff"]
        assert [s["name"] for s in body["stages"]] == ["load", "chunk", "embed", "store"]
        again = await http.post(
            "/api/v1/documents", json=doc_body(tenant, K_STEWARD, LEAVE, ["all-staff"]), headers=hdr(K_STEWARD)
        )
        assert again.status_code == 200 and again.json()["outcome"] == "unchanged"
        assert [s["status"] for s in again.json()["stages"]] == ["completed", "skipped", "skipped", "skipped"]


async def test_identical_content_with_different_groups_is_an_acl_conflict():
    async with running_app() as (http, _, tenant, _):
        await http.post(
            "/api/v1/documents", json=doc_body(tenant, K_STEWARD, LEAVE, ["all-staff"]), headers=hdr(K_STEWARD)
        )
        conflict = await http.post(
            "/api/v1/documents", json=doc_body(tenant, K_STEWARD, LEAVE, ["hr"]), headers=hdr(K_STEWARD)
        )
        assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "ACL_CONFLICT"


async def test_reader_cannot_ingest_and_contributor_cannot_grant_a_group_it_does_not_hold():
    async with running_app() as (http, _, tenant, _):
        reader = await http.post(
            "/api/v1/documents", json=doc_body(tenant, K_READER, LEAVE, ["all-staff"]), headers=hdr(K_READER)
        )
        assert reader.status_code == 403 and reader.json()["error"]["code"] == "ROLE_REQUIRED"
        grant = await http.post(
            "/api/v1/documents", json=doc_body(tenant, K_CONTRIB, EXPENSES, ["hr"]), headers=hdr(K_CONTRIB)
        )
        assert grant.status_code == 403 and grant.json()["error"]["code"] == "GROUP_NOT_HELD"


async def test_body_identity_must_match_the_credential():
    async with running_app() as (http, _, tenant, other):
        mismatch = await http.post(
            "/api/v1/documents", json=doc_body(other, K_STEWARD, LEAVE, ["all-staff"]), headers=hdr(K_STEWARD)
        )
        assert mismatch.status_code == 403 and mismatch.json()["error"]["code"] == "IDENTITY_MISMATCH"
        wrong_caller = await http.post(
            "/api/v1/agent/runs",
            json={**run_body(tenant, K_STEWARD, "leave policy?"), "caller_id": "someone-else"},
            headers=hdr(K_STEWARD, "k-1"),
        )
        assert wrong_caller.status_code == 403


async def test_filename_and_size_boundaries_return_stable_codes():
    async with running_app(max_document_bytes=200) as (http, _, tenant, _):
        bad_name = await http.post(
            "/api/v1/documents",
            json=doc_body(tenant, K_STEWARD, LEAVE, ["all-staff"], "run.exe"),
            headers=hdr(K_STEWARD),
        )
        assert bad_name.status_code == 422 and bad_name.json()["error"]["code"] == "FILENAME_INVALID"
        big = await http.post(
            "/api/v1/documents", json=doc_body(tenant, K_STEWARD, "x" * 201, ["all-staff"]), headers=hdr(K_STEWARD)
        )
        assert big.status_code == 413 and big.json()["error"]["code"] == "DOCUMENT_TOO_LARGE"
        exact = await http.post(
            "/api/v1/documents", json=doc_body(tenant, K_STEWARD, "y" * 200, ["all-staff"]), headers=hdr(K_STEWARD)
        )
        assert exact.status_code == 201


async def test_visibility_list_and_detail_follow_the_callers_groups():
    async with running_app() as (http, _, tenant, _):
        leave_id, salary_id, _ = await seed(http, tenant)
        reader_docs = (await http.get("/api/v1/documents", headers=hdr(K_READER))).json()
        hr_docs = (await http.get("/api/v1/documents", headers=hdr(K_HR_READER))).json()
        assert {d["filename"] for d in reader_docs} == {"leave.md", "expenses.md"}
        assert {d["filename"] for d in hr_docs} == {"salary.md"}
        assert (await http.get(f"/api/v1/documents/{leave_id}", headers=hdr(K_READER))).status_code == 200
        detail = (await http.get(f"/api/v1/documents/{leave_id}", headers=hdr(K_READER))).json()
        assert detail["chunks"][0]["preview"].startswith("Employees accrue")


async def test_delete_is_steward_only_and_limited_to_visible_documents():
    async with running_app() as (http, _, tenant, _):
        _, salary_id, _ = await seed(http, tenant)
        contributor = await http.delete(f"/api/v1/documents/{salary_id}", headers=hdr(K_CONTRIB))
        assert contributor.status_code == 403
        invisible = await http.delete(f"/api/v1/documents/{salary_id}", headers=hdr(K_READER))
        assert invisible.status_code == 403 and invisible.json()["error"]["code"] == "ROLE_REQUIRED"
        ok = await http.delete(f"/api/v1/documents/{salary_id}", headers=hdr(K_STEWARD))
        assert ok.status_code == 204
        assert (await http.get(f"/api/v1/documents/{salary_id}", headers=hdr(K_STEWARD))).status_code == 404


async def test_search_returns_visible_hits_and_a_count_of_denied_chunks_only():
    async with running_app() as (http, _, tenant, _):
        await seed(http, tenant)
        response = await http.post("/api/v1/search", json={"query": "annual leave accrued"}, headers=hdr(K_READER))
        body = response.json()
        assert response.status_code == 200 and body["enforced_in"] == "sql_where_clause"
        assert body["groups"] == ["all-staff"]
        assert body["denied_chunk_count"] == 1  # the one HR chunk is counted, not returned
        assert body["hits"] and all(h["filename"] != "salary.md" for h in body["hits"])
        assert HR_SECRET not in response.text


async def test_agent_run_answers_with_citations_and_a_full_trace():
    async with running_app() as (http, _, tenant, _):
        leave_id, _, _ = await seed(http, tenant)
        response = await http.post(
            "/api/v1/agent/runs",
            json=run_body(tenant, K_READER, "How is annual leave accrued?"),
            headers=hdr(K_READER, "run-1"),
        )
        assert response.status_code == 201 and response.headers["Idempotent-Replayed"] == "false"
        run = response.json()
        assert run["status"] == "answered" and "1.5 days" in run["answer"]
        assert run["citations"][0]["document_id"] == leave_id
        assert run["access"]["enforced_in"] == "sql_where_clause"
        assert run["access"]["groups"] == ["all-staff"] and run["access"]["denied_chunk_count"] == 1
        assert [t["node"] for t in run["trace"]] == [
            "validate_request",
            "resolve_access",
            "retrieve_chunks",
            "screen_context",
            "compose_answer",
            "verify_citations",
        ]
        assert HR_SECRET not in response.text


async def test_replaying_an_idempotency_key_returns_the_same_run_and_a_changed_request_conflicts():
    async with running_app() as (http, _, tenant, _):
        await seed(http, tenant)
        body = run_body(tenant, K_READER, "How is annual leave accrued?")
        first = await http.post("/api/v1/agent/runs", json=body, headers=hdr(K_READER, "replay-1"))
        replay = await http.post("/api/v1/agent/runs", json=body, headers=hdr(K_READER, "replay-1"))
        assert first.status_code == 201 and replay.status_code == 200
        assert replay.headers["Idempotent-Replayed"] == "true"
        assert replay.json()["run_id"] == first.json()["run_id"]
        changed = await http.post(
            "/api/v1/agent/runs",
            json=run_body(tenant, K_READER, "What about expenses?"),
            headers=hdr(K_READER, "replay-1"),
        )
        assert changed.status_code == 409 and changed.json()["error"]["code"] == "CONFLICT"


async def test_missing_idempotency_key_is_a_validation_error_not_a_run():
    async with running_app() as (http, _, tenant, _):
        response = await http.post(
            "/api/v1/agent/runs", json=run_body(tenant, K_READER, "leave?"), headers=hdr(K_READER)
        )
        assert response.status_code == 422 and response.json()["error"]["code"] == "VALIDATION_FAILED"


async def test_an_unanswerable_question_is_insufficient_evidence_not_an_invented_answer():
    async with running_app() as (http, _, tenant, _):
        await seed(http, tenant)
        response = await http.post(
            "/api/v1/agent/runs",
            json=run_body(tenant, K_READER, "What is the parking policy?"),
            headers=hdr(K_READER, "park-1"),
        )
        run = response.json()
        assert run["status"] == "insufficient_evidence" and run["citations"] == []


async def test_deadline_exceeded_is_reported_as_a_timed_out_run():
    async with running_app(embedder=SlowEmbedder(delay=1.0)) as (http, _, tenant, _):
        await seed(http, tenant)
        response = await http.post(
            "/api/v1/agent/runs",
            json=run_body(tenant, K_READER, "How is annual leave accrued?", deadline_ms=500),
            headers=hdr(K_READER, "slow-1"),
        )
        assert response.status_code == 201
        assert response.json()["status"] == "timed_out" and response.json()["error_code"] == "DEADLINE_EXCEEDED"


async def test_dependency_timeout_is_a_failed_run_with_a_stable_code_and_no_answer():
    async with running_app(embedder=BrokenEmbedder()) as (http, _, tenant, _):
        response = await http.post(
            "/api/v1/agent/runs",
            json=run_body(tenant, K_READER, "How is annual leave accrued?"),
            headers=hdr(K_READER, "dep-1"),
        )
        run = response.json()
        assert run["status"] == "failed" and run["error_code"] == "DEPENDENCY_TIMEOUT" and run["answer"] == ""


async def test_search_surfaces_a_dependency_timeout_as_504():
    async with running_app(embedder=BrokenEmbedder()) as (http, _, _, _):
        response = await http.post("/api/v1/search", json={"query": "annual leave"}, headers=hdr(K_READER))
        assert response.status_code == 504 and response.json()["error"]["code"] == "DEPENDENCY_TIMEOUT"


async def test_unknown_commit_outcome_is_503_and_the_same_key_reconciles(monkeypatch):
    async with running_app() as (http, app, tenant, _):
        await seed(http, tenant)
        store = app.state.store
        original = store.save_run

        async def unknown(*args, **kwargs):
            raise CommitOutcomeUnknown("COMMIT result not received")

        monkeypatch.setattr(store, "save_run", unknown)
        body = run_body(tenant, K_READER, "How is annual leave accrued?")
        failed = await http.post("/api/v1/agent/runs", json=body, headers=hdr(K_READER, "unknown-1"))
        assert failed.status_code == 503 and failed.json()["error"]["code"] == "UNKNOWN_OUTCOME"
        monkeypatch.setattr(store, "save_run", original)
        retry = await http.post("/api/v1/agent/runs", json=body, headers=hdr(K_READER, "unknown-1"))
        assert retry.status_code == 201 and retry.json()["status"] == "answered"


async def test_runs_are_private_to_their_creator_even_inside_one_tenant():
    async with running_app() as (http, _, tenant, _):
        await seed(http, tenant)
        created = await http.post(
            "/api/v1/agent/runs",
            json=run_body(tenant, K_READER, "How is annual leave accrued?"),
            headers=hdr(K_READER, "private-1"),
        )
        run_id = created.json()["run_id"]
        assert (await http.get(f"/api/v1/agent/runs/{run_id}", headers=hdr(K_READER))).status_code == 200
        assert (await http.get(f"/api/v1/agent/runs/{run_id}", headers=hdr(K_CONTRIB))).status_code == 404
        mine = (await http.get("/api/v1/agent/runs", headers=hdr(K_READER))).json()
        theirs = (await http.get("/api/v1/agent/runs", headers=hdr(K_CONTRIB))).json()
        assert any(r["id"] == run_id for r in mine) and not any(r["id"] == run_id for r in theirs)


async def test_audit_and_metrics_are_steward_only_and_contain_no_document_text():
    async with running_app() as (http, _, tenant, _):
        await seed(http, tenant)
        await http.post(
            "/api/v1/agent/runs",
            json=run_body(tenant, K_STEWARD, "How is annual leave accrued?"),
            headers=hdr(K_STEWARD, "audit-1"),
        )
        audit = await http.get("/api/v1/audit", headers=hdr(K_STEWARD))
        assert audit.status_code == 200 and any(e["action"] == "agent_run" for e in audit.json())
        assert LEAVE not in audit.text and HR_SECRET not in audit.text
        assert (await http.get("/api/v1/audit", headers=hdr(K_READER))).status_code == 403
        metrics = await http.get("/metrics", headers=hdr(K_STEWARD))
        assert metrics.status_code == 200 and "p13_agent_runs" in metrics.text
        assert (await http.get("/metrics", headers=hdr(K_READER))).status_code == 403


async def test_code_explained_reads_only_the_allowlist():
    async with running_app() as (http, _, _, _):
        ok = await http.get("/api/v1/code/policy", headers=hdr(K_READER))
        assert ok.status_code == 200 and "def may_read" in ok.json()["source"]
        for bad in ("../../deploy/init", "config", "main.py", "..%2Fconfig"):
            denied = await http.get(f"/api/v1/code/{bad}", headers=hdr(K_READER))
            assert denied.status_code in (404, 422), bad


async def test_run_rate_limit_returns_429_after_the_window_quota():
    async with running_app(runs_per_minute=2) as (http, _, tenant, _):
        await seed(http, tenant)
        codes = []
        for index in range(3):
            response = await http.post(
                "/api/v1/agent/runs",
                json=run_body(tenant, K_READER, "How is annual leave accrued?"),
                headers=hdr(K_READER, f"rate-{index}"),
            )
            codes.append(response.status_code)
        assert codes == [201, 201, 429]


async def test_openapi_has_summaries_tags_and_examples_for_every_operation():
    async with running_app() as (http, _, _, _):
        spec = (await http.get("/openapi.json")).json()
        assert spec["info"]["title"].startswith("P13")
        for path, methods in spec["paths"].items():
            for method, operation in methods.items():
                assert operation.get("summary"), f"{method} {path} has no summary"
                assert operation.get("tags"), f"{method} {path} has no tag"
        assert "examples" in spec["components"]["schemas"]["AgentRunRequest"]


async def test_the_fixture_embedder_is_the_default_provider_in_session():
    async with running_app() as (http, _, _, _):
        session = (await http.get("/api/v1/session", headers=hdr(K_STEWARD))).json()
        assert session["provider"] == "fixture" and session["embedding_dimension"] == 384
        assert FixtureEmbedder.dimension == 384
