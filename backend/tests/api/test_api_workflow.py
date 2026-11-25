"""The complete disruption-response workflow through HTTP: submission, review gate, decisions, manual review,
duplicates, restart and resume, reports only after approval, and no bypass of graph or database rules."""

from __future__ import annotations

import threading

import pytest

from tests.support.graph import RATIONALE, SENTINEL_KEY

SHORT_ON_STOCK = [{"use_on_hand_units": 200, "actions": [
    {"supplier_id": "SUP-BRIGHTON", "item_id": "ITEM-VALVE-200", "quantity": 600, "logistics_option_id": "LOG-ROAD-01"}]}]


def submitted(api, case_id="DEMO-001", **kw):
    resp = api.submit(case_id, **kw)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_full_happy_path_over_http(api):
    sub = submitted(api)
    run = sub["run_id"]
    assert sub["status"] == "awaiting_approval" and sub["case_id"] == "DEMO-001"
    assert sub["pending_action"]["kind"] == "manager_approval"
    assert api.get(f"/runs/{run}/report").status_code == 404  # no report before approval

    detail = api.get(f"/runs/{run}", who="compliance").json()
    assert len(detail["scenarios"]) == 2 and all(len(s["checks"]) == 4 for s in detail["scenarios"])
    assert detail["comparison"]["ranking"] and detail["selected_scenario_id"] is None
    assert detail["evidence"]["overall"] == "evidenced" and detail["evidence"]["items"]
    assert detail["report_available"] is False and detail["data_flags"] == []

    chosen = detail["comparison"]["ranking"][1]["scenario_id"]
    done = api.post(f"/runs/{run}/decision", {"decision": "approve", "scenario_id": chosen, "rationale": RATIONALE})
    assert done.status_code == 200 and done.json()["status"] == "completed" and done.json()["pending_action"] is None
    report = api.get(f"/runs/{run}/report", who="expert").json()
    assert report["selected_scenario_id"] == chosen
    body = report["report"]
    assert body["decision"]["approver_id"] == "U-MGR-01" and body["selected_scenario"]["actions"][0]["citations"]
    history = api.get(f"/runs/{run}/history").json()
    assert [d["decision"] for d in history["decisions"]] == ["approve"]
    assert [e["node"] for e in history["node_events"]][-2:] == ["manager_approval", "reporting"]
    assert run in {r["run_id"] for r in api.get("/runs").json()}
    assert run in {r["run_id"] for r in api.get("/runs", params={"case_id": "DEMO-001"}).json()}


def test_invalid_decisions_are_rejected_and_the_run_stays_paused(api_factory):
    api = api_factory(None)
    from tests.support.graph import proposals_payload
    api.llm.default = proposals_payload(api.picker, "DEMO-001", extra=SHORT_ON_STOCK)
    run = submitted(api)["run_id"]
    detail = api.get(f"/runs/{run}").json()
    infeasible = next(s["scenario_id"] for s in detail["scenarios"] if s["validation_status"] == "infeasible")
    cases = [
        ({"decision": "approve", "scenario_id": infeasible, "rationale": RATIONALE}, 409),
        ({"decision": "approve", "scenario_id": "not-a-scenario", "rationale": RATIONALE}, 409),
        ({"decision": "approve", "rationale": RATIONALE}, 422),  # approve requires scenario_id
        ({"decision": "approve", "scenario_id": infeasible, "rationale": "too short"}, 422),
        ({"decision": "select", "rationale": RATIONALE}, 422),
        ({"decision": "reject", "rationale": RATIONALE, "action": "approve"}, 422),  # no free-text action field
        ({"decision": "reject", "scenario_id": infeasible, "rationale": RATIONALE}, 422),
    ]
    for body, code in cases:
        resp = api.post(f"/runs/{run}/decision", body)
        assert resp.status_code == code, (body, resp.text)
    assert api.post(f"/runs/{run}/manual-review", {"action": "close", "rationale": RATIONALE}).status_code == 409
    assert api.post("/runs/not-a-uuid/decision", {"decision": "reject", "rationale": RATIONALE}).status_code == 404
    after = api.get(f"/runs/{run}").json()
    assert after["status"] == "awaiting_approval" and api.get(f"/runs/{run}/history").json()["decisions"] == []


def test_duplicate_decision_is_rejected(api):
    sub = submitted(api)
    body = {"decision": "approve", "scenario_id": sub["pending_action"]["feasible_scenario_ids"][0],
            "rationale": RATIONALE}
    assert api.post(f"/runs/{sub['run_id']}/decision", body).status_code == 200
    second = api.post(f"/runs/{sub['run_id']}/decision", body)
    assert second.status_code == 409 and second.json()["error_code"] == "conflict"
    assert len(api.get(f"/runs/{sub['run_id']}/history").json()["decisions"]) == 1


def test_concurrent_duplicate_decisions_resume_the_run_once(api):
    sub = submitted(api)
    body = {"decision": "approve", "scenario_id": sub["pending_action"]["feasible_scenario_ids"][0],
            "rationale": RATIONALE}
    results = []
    threads = [threading.Thread(target=lambda: results.append(api.post(f"/runs/{sub['run_id']}/decision", body)))
               for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(r.status_code for r in results) == [200, 409]
    history = api.get(f"/runs/{sub['run_id']}/history").json()
    assert len(history["decisions"]) == 1 and len([e for e in history["node_events"] if e["node"] == "reporting"]) == 1


def test_paused_run_resumes_after_an_application_restart(api):
    sub = submitted(api)
    api.restart()
    detail = api.get(f"/runs/{sub['run_id']}").json()
    assert detail["status"] == "awaiting_approval" and detail["pending_action"] == sub["pending_action"]
    resp = api.post(f"/runs/{sub['run_id']}/decision", {"decision": "approve", "rationale": RATIONALE,
                                                         "scenario_id": sub["pending_action"]["feasible_scenario_ids"][0]})
    assert resp.status_code == 200 and resp.json()["status"] == "completed"
    assert len(api.llm.calls) == 1  # resuming never re-runs generation


def test_reject_and_request_changes_routing(api_factory):
    api = api_factory("DEMO-001")
    rejected = submitted(api)
    r = api.post(f"/runs/{rejected['run_id']}/decision", {"decision": "reject", "rationale": RATIONALE}).json()
    assert r["status"] == "manual_review" and r["pending_action"]["reason_code"] == "manager_rejected"
    assert r["selected_scenario_id"] is None
    changed = submitted(api, reference="DEMO-001-B")  # DEMO-001 is held by the rejected run under review
    c = api.post(f"/runs/{changed['run_id']}/decision",
                 {"decision": "request_changes", "rationale": "Please prefer road freight only."}).json()
    assert c["status"] == "awaiting_approval" and c["pending_action"]["attempt_in_budget"] == 2
    c2 = api.post(f"/runs/{changed['run_id']}/decision",
                  {"decision": "request_changes", "rationale": "Please prefer road freight only."}).json()
    assert c2["status"] == "manual_review" and c2["pending_action"]["reason_code"] == "request_changes_budget_exhausted"


def test_manual_review_routing_over_http(api_factory):
    api = api_factory("DEMO-002")
    sub = submitted(api, "DEMO-002")
    run = sub["run_id"]
    assert sub["status"] == "manual_review"
    assert sub["pending_action"]["reason_code"] == "insufficient_feasible_scenarios"
    assert sub["pending_action"]["allowed_actions"] == ["regenerate", "close", "escalate"]
    again = api.post(f"/runs/{run}/manual-review", {"action": "regenerate", "rationale": RATIONALE}).json()
    assert again["status"] == "manual_review" and again["pending_action"]["review_seq"] == 2
    assert again["counters"]["budget_seq"] == 2 and again["counters"]["manual_review_retries_used"] == 1
    assert api.post(f"/runs/{run}/decision", {"decision": "reject", "rationale": RATIONALE}).status_code == 409
    closed = api.post(f"/runs/{run}/manual-review", {"action": "close", "rationale": RATIONALE}).json()
    assert closed["status"] == "closed" and closed["pending_action"] is None
    assert api.get(f"/runs/{run}/report").status_code == 404
    assert api.post(f"/runs/{run}/manual-review", {"action": "close", "rationale": RATIONALE}).status_code == 409


def test_stale_evidence_review_policy_and_expert_consultation(api_factory):
    api = api_factory("DEMO-001")
    sub = submitted(api, "DEMO-006")
    run = sub["run_id"]
    assert sub["pending_action"]["reason_code"] == "stale_source"
    assert sub["pending_action"]["allowed_actions"] == ["close", "escalate"]
    blocked = api.post(f"/runs/{run}/manual-review", {"action": "retry_retrieval", "rationale": RATIONALE})
    assert blocked.status_code == 409
    notes = {"consulted_user_id": "U-EXP-01", "notes": "SOP review is overdue; a reviewed version is pending."}
    assert api.post(f"/runs/{run}/manual-review/consultations", notes).status_code == 201
    assert api.post(f"/runs/{run}/manual-review/consultations", notes).status_code == 201  # identical replay
    conflict = dict(notes, notes="A different note for the same expert and case.")
    assert api.post(f"/runs/{run}/manual-review/consultations", conflict).status_code == 409
    not_expert = dict(notes, consulted_user_id="U-BIZ-01")
    assert api.post(f"/runs/{run}/manual-review/consultations", not_expert).status_code == 422
    assert len(api.get(f"/runs/{run}/history").json()["consultations"]) == 1
    escalated = api.post(f"/runs/{run}/manual-review", {"action": "escalate", "rationale": RATIONALE}).json()
    assert escalated["status"] == "escalated"
    assert api.post(f"/runs/{run}/manual-review/consultations", notes).status_code == 409


def test_retrieval_retry_after_correction_over_http(api_factory):
    from tests.support.graph import add_corrected_sop
    api = api_factory("DEMO-001")
    run = submitted(api, "DEMO-006")["run_id"]
    add_corrected_sop(api.pack_manifest)
    api.ingest()
    assert api.get(f"/runs/{run}").json()["pending_action"]["allowed_actions"] == ["retry_retrieval", "close", "escalate"]
    resp = api.post(f"/runs/{run}/manual-review", {"action": "retry_retrieval", "rationale": RATIONALE}).json()
    assert resp["status"] == "awaiting_approval" and resp["evidence"]["retrieval_round"] == 2


@pytest.mark.parametrize("kwargs, code", [
    ({"filename": "signal.txt"}, "INVALID_FILE_TYPE"),
    ({"content_type": "text/plain"}, "INVALID_CONTENT_TYPE"),
    ({"content": b"{" + b" " * 80_000 + b"}"}, "FILE_TOO_LARGE"),
    ({"content": b"\xff\xfe{"}, "INVALID_ENCODING"),
    ({"content": b"{not json"}, "MALFORMED_JSON"),
])
def test_invalid_uploads_are_recorded_as_failed_runs(api, kwargs, code):
    resp = api.submit("DEMO-001", **kwargs)
    assert resp.status_code == 422 and resp.json()["error_code"] == "invalid_input"
    assert resp.json()["details"][0]["code"] == code
    run = api.get(f"/runs/{resp.json()['run_id']}").json()
    assert run["status"] == "failed" and run["error"]["code"] == code and api.llm.calls == []


def test_upload_without_a_file_creates_no_run(api):
    resp = api.client.post("/cases", headers=api.as_("business"))
    assert resp.status_code == 422 and api.repos.runs.list_runs() == []


def test_demo_007_invalid_signal_over_http(api):
    resp = api.submit("DEMO-007")
    assert resp.status_code == 422 and resp.json()["details"][0]["code"] == "SCHEMA_INVALID"


def test_secrets_never_appear_in_any_response(api):
    sub = submitted(api)
    texts = [api.get(f"/runs/{sub['run_id']}").text, api.get(f"/runs/{sub['run_id']}/history").text,
             api.get("/ready", who="admin").text, api.get("/knowledge/sources").text]
    done = api.post(f"/runs/{sub['run_id']}/decision", {"decision": "approve", "rationale": RATIONALE,
                                                        "scenario_id": sub["pending_action"]["feasible_scenario_ids"][0]})
    texts += [done.text, api.get(f"/runs/{sub['run_id']}/report").text]
    assert all(SENTINEL_KEY not in t for t in texts)
