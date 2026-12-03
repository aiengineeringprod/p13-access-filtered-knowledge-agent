"""Contract validation (positive, negative and boundary) and the deny-by-default access policy."""

import pytest
from pydantic import ValidationError

from app.access.policy import AccessScope, may_assign, may_delete, may_read, may_write, scope_for
from app.contracts import AgentRunRequest, DocumentSubmission, Principal, SearchRequest

VALID_DOC = {
    "tenant_id": "northwind",
    "caller_id": "ana",
    "purpose": "Load the leave policy",
    "filename": "leave.md",
    "allowed_groups": ["hr"],
    "text": "Annual leave accrues monthly.",
}
VALID_RUN = {
    "tenant_id": "northwind",
    "caller_id": "ana",
    "purpose": "Answer a leave question",
    "question": "How is leave accrued?",
}


def test_document_submission_accepts_a_valid_body_and_sorts_groups():
    doc = DocumentSubmission(**{**VALID_DOC, "allowed_groups": ["hr", "all-staff", "hr"]})
    assert doc.allowed_groups == ["all-staff", "hr"]


@pytest.mark.parametrize(
    "changes",
    [
        {"allowed_groups": []},  # boundary: at least one group
        {"allowed_groups": [f"g{i}" for i in range(9)]},  # boundary: at most eight groups
        {"allowed_groups": ["HR"]},  # group names are lowercase
        {"allowed_groups": ["has space"]},
        {"text": ""},
        {"text": "bad\x00byte"},  # NUL rejected at the contract
        {"tenant_id": "bad tenant!"},
        {"purpose": "hi"},  # boundary: five characters minimum
        {"unexpected": "field"},  # extra fields are rejected
        {"filename": "x" * 256},  # boundary: 255 characters maximum
    ],
)
def test_document_submission_rejects_invalid_bodies(changes):
    with pytest.raises(ValidationError):
        DocumentSubmission(**{**VALID_DOC, **changes})


def test_document_submission_accepts_exactly_eight_groups():
    groups = [f"g{i}" for i in range(8)]
    assert len(DocumentSubmission(**{**VALID_DOC, "allowed_groups": groups}).allowed_groups) == 8


@pytest.mark.parametrize("deadline,ok", [(499, False), (500, True), (20000, True), (20001, False)])
def test_run_deadline_boundaries(deadline, ok):
    if ok:
        assert AgentRunRequest(**VALID_RUN, deadline_ms=deadline).deadline_ms == deadline
    else:
        with pytest.raises(ValidationError):
            AgentRunRequest(**VALID_RUN, deadline_ms=deadline)


@pytest.mark.parametrize("top_k,ok", [(0, False), (1, True), (8, True), (9, False)])
def test_top_k_boundaries(top_k, ok):
    if ok:
        assert AgentRunRequest(**VALID_RUN, top_k=top_k).top_k == top_k
    else:
        with pytest.raises(ValidationError):
            AgentRunRequest(**VALID_RUN, top_k=top_k)


def test_run_request_cannot_carry_groups_or_roles():
    with pytest.raises(ValidationError):
        AgentRunRequest(**VALID_RUN, groups=["hr"])  # identity comes from the credential only


def test_search_query_minimum_length():
    with pytest.raises(ValidationError):
        SearchRequest(query="ab")
    assert SearchRequest(query="abc").top_k == 4


def test_principal_rejects_uppercase_groups_and_unknown_roles():
    with pytest.raises(ValidationError):
        Principal(tenant_id="t", caller_id="c", role="reader", groups=["HR"])
    with pytest.raises(ValidationError):
        Principal(tenant_id="t", caller_id="c", role="admin", groups=[])


def scope(groups, role="reader"):
    return AccessScope(tenant_id="t", caller_id="c", role=role, groups=tuple(groups))


def test_no_groups_denies_everything_including_unlabelled_documents():
    assert may_read(scope([]), ["all-staff"]) is False
    assert may_read(scope([]), []) is False


def test_shared_group_allows_and_disjoint_groups_deny():
    assert may_read(scope(["hr", "all-staff"]), ["all-staff", "finance"]) is True
    assert may_read(scope(["hr"]), ["finance"]) is False


def test_group_matching_is_exact_not_prefix_or_case_folded():
    assert may_read(scope(["hr"]), ["hr-leaders"]) is False
    assert may_read(scope(["hr"]), ["HR"]) is False


def test_assignment_requires_holding_every_group():
    assert may_assign(scope(["hr", "all-staff"]), ["all-staff"]) is True
    assert may_assign(scope(["all-staff"]), ["hr"]) is False  # cannot grant a group you do not hold
    assert may_assign(scope(["hr", "all-staff"]), ["hr", "finance"]) is False  # one missing group is enough
    assert may_assign(scope(["hr"]), []) is False  # boundary: empty grants nobody


def test_role_gates_writes_and_deletes():
    assert may_write(scope([], "reader")) is False
    assert may_write(scope([], "contributor")) is True
    assert may_delete(scope([], "contributor")) is False
    assert may_delete(scope([], "steward")) is True


def test_scope_for_deduplicates_and_sorts_and_ignores_nothing_else():
    principal = Principal(tenant_id="t", caller_id="c", role="steward", groups=["hr", "all-staff"])
    built = scope_for(principal)
    assert built.groups == ("all-staff", "hr")
    assert built.tenant_id == "t" and built.caller_id == "c"
