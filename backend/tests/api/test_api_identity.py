"""Identity and role-based authorization on every endpoint; consistent error bodies; route inventory."""

from __future__ import annotations

import pytest

RUN = "00000000-0000-4000-8000-000000000000"
DECISION = {"decision": "reject", "rationale": "Rejecting for test purposes only."}
REVIEW = {"action": "close", "rationale": "Closing for test purposes only."}
ENDPOINTS = [  # (method, path, body)
    ("GET", "/ready", None), ("GET", "/me", None), ("GET", "/runs", None), ("GET", f"/runs/{RUN}", None),
    ("GET", f"/runs/{RUN}/history", None), ("GET", f"/runs/{RUN}/report", None), ("GET", "/knowledge/sources", None), ("GET", "/reference", None),
    ("GET", "/knowledge/chunks/IB-x:DOC:v1:s1:c0", None),
    ("POST", "/knowledge/ask", {"question": "What is the spend approval policy?"}),
    ("POST", f"/runs/{RUN}/decision", DECISION), ("POST", f"/runs/{RUN}/manual-review", REVIEW),
    ("POST", f"/runs/{RUN}/manual-review/consultations", {"consulted_user_id": "U-EXP-01",
                                                          "notes": "Expert reviewed the stale SOP."}),
]


def call(api, method, path, body, headers):
    if method == "GET":
        return api.client.get(path, headers=headers)
    return api.client.post(path, headers=headers, json=body)


@pytest.mark.parametrize("method, path, body", ENDPOINTS)
@pytest.mark.parametrize("headers, reason", [
    ({}, "missing"), ({"X-User-Id": "U-NOBODY"}, "unknown"), ({"X-User-Id": "U-MGR-02"}, "inactive"),
    ({"X-User-Id": "bad id; DROP TABLE users"}, "malformed"),
])
def test_every_protected_endpoint_requires_a_valid_active_user(api, method, path, body, headers, reason):
    resp = call(api, method, path, body, headers)
    assert resp.status_code == 401, (reason, resp.text)
    assert resp.json()["error_code"] == "unauthenticated" and set(resp.json()) <= {"error_code", "message"}


def test_submission_requires_cases_upload_roles(api):
    for who in ("expert", "admin", "compliance"):
        assert api.submit("DEMO-001", who=who).status_code == 403
    assert api.repos.runs.list_runs() == []  # nothing was created


@pytest.mark.parametrize("who", ["business", "expert", "admin", "compliance"])
def test_only_managers_decide_or_review(api, who):
    for path, body in ((f"/runs/{RUN}/decision", DECISION), (f"/runs/{RUN}/manual-review", REVIEW),
                       (f"/runs/{RUN}/recovery-analysis", {})):
        resp = api.post(path, body, who=who)
        assert resp.status_code == 403 and resp.json()["error_code"] == "forbidden"


@pytest.mark.parametrize("who", ["business", "manager", "expert", "admin", "compliance"])
def test_read_endpoints_allow_every_active_role(api, who):
    assert api.get("/runs", who=who).status_code == 200
    assert api.get("/knowledge/sources", who=who).status_code == 200


def test_ready_is_admin_only_and_health_is_open(api):
    assert api.client.get("/health").status_code == 200
    assert api.get("/ready", who="manager").status_code == 403
    resp = api.get("/ready", who="admin")
    assert resp.status_code == 200 and "gsk_" not in resp.text


def test_client_supplied_role_is_ignored(api):
    resp = api.client.post(f"/runs/{RUN}/decision", json=DECISION,
                           headers={"X-User-Id": "U-BIZ-01", "X-User-Role": "supply_chain_manager"})
    assert resp.status_code == 403


def test_route_inventory_has_no_bypass_endpoints(api):
    paths = {p: set(m) for p, m in api.app.openapi()["paths"].items()}
    assert paths == {
        "/health": {"get"}, "/ready": {"get"}, "/cases": {"post"}, "/runs": {"get"}, "/runs/{run_id}": {"get"},
        "/runs/{run_id}/history": {"get"}, "/runs/{run_id}/report": {"get"},
        "/runs/{run_id}/decision": {"post"}, "/runs/{run_id}/manual-review": {"post"},
        "/runs/{run_id}/manual-review/consultations": {"post"}, "/knowledge/sources": {"get"},
        "/knowledge/ask": {"post"},
        # frontend additions (docs/frontend_api_additions.md A1, A2): read-only
        "/me": {"get"}, "/identities": {"get"},
        # Stage 4 additions (A3, A6): read-only
        "/reference": {"get"}, "/knowledge/chunks/{chunk_id}": {"get"},
        # Recovery Advisor (docs/design/recovery_advisor.md): advisory; managers only for POST, writes only
        # recovery_analyses (no run, decision, selection or scenario change)
        "/runs/{run_id}/recovery-analysis": {"post"}, "/runs/{run_id}/recovery-analyses": {"get"},
        # Notice Reader (docs/design/notice_reader.md): read-only, submitters only, creates nothing
        "/notices/read": {"post"},
        # Administration and knowledge approval (docs/design/admin_and_expert.md): role-checked, reasons recorded
        "/admin/users": {"get", "post"}, "/admin/users/{user_id}": {"patch"}, "/admin/settings": {"get", "put"},
        "/admin/settings/history": {"get"}, "/admin/events": {"get"}, "/knowledge/drafts": {"get"},
        "/knowledge/drafts/{doc_id}/{version}/preview": {"get"}, "/knowledge/drafts/{doc_id}/{version}/approve": {"post"},
        "/knowledge/drafts/{doc_id}/{version}/reject": {"post"}, "/knowledge/sources/{doc_id}/{version}/retire": {"post"},
        "/knowledge/decisions": {"get"}}


def test_validation_errors_do_not_echo_input_and_have_locations(api):
    resp = api.post(f"/runs/{RUN}/decision", {"decision": "approve", "rationale": "x", "secret": "gsk_LEAKME"})
    assert resp.status_code == 422 and resp.json()["error_code"] == "validation_error"
    assert resp.json()["details"] and "gsk_LEAKME" not in resp.text


def test_unexpected_errors_are_generic_500_without_internals(api, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("sqlite3 at C:/secret/path.db failed: Traceback")

    monkeypatch.setattr(api.app.state.repos.runs, "list_runs", boom)
    resp = api.get("/runs")
    assert resp.status_code == 500
    assert resp.json() == {"error_code": "internal_error", "message": "an internal error occurred"}
