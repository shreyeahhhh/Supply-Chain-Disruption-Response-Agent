"""Recovery Advisor endpoints: POST /runs/{id}/recovery-analysis and GET /runs/{id}/recovery-analyses."""

from __future__ import annotations

from tests.graph.test_recovery_advisor import good_assessment

RATIONALE = "Reviewed the recovery options; closing and resubmitting with a revised notice."


def _review_run(api_factory, case_id="DEMO-004"):
    api = api_factory(case_id, sub=case_id)
    resp = api.submit(case_id)
    assert resp.status_code == 201 and resp.json()["status"] == "manual_review"
    return api, resp.json()["run_id"]


def test_manager_analyses_and_every_role_can_read(api_factory):
    api, run_id = _review_run(api_factory)
    api.llm.script = [good_assessment(api.repos)]
    resp = api.client.post(f"/runs/{run_id}/recovery-analysis", headers=api.as_("manager"))
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["analysis_seq"] == 1 and body["assessment_status"] == "assessed" and body["requested_by"] == "U-MGR-01"
    spend = next(o for o in body["options"]["options"] if o["kind"] == "spend_limit")
    assert spend["required"]["approved_spend_limit_cents"] == 4_150_000
    for who in ("business", "manager", "expert", "compliance", "admin"):
        listed = api.get(f"/runs/{run_id}/recovery-analyses", who=who)
        assert listed.status_code == 200 and [a["analysis_seq"] for a in listed.json()] == [1]
    history = api.get(f"/runs/{run_id}/history", who="compliance").json()
    assert [a["analysis_seq"] for a in history["recovery_analyses"]] == [1]
    detail = api.get(f"/runs/{run_id}").json()
    assert detail["status"] == "manual_review" and detail["pending_action"]["allowed_actions"] == [
        "regenerate", "close", "escalate"]
    # the existing review actions still work, and the analysis stays in the record
    closed = api.post(f"/runs/{run_id}/manual-review", {"action": "close", "rationale": RATIONALE})
    assert closed.status_code == 200 and closed.json()["status"] == "closed"
    again = api.client.post(f"/runs/{run_id}/recovery-analysis", headers=api.as_("manager"))
    assert again.status_code == 409
    assert len(api.get(f"/runs/{run_id}/recovery-analyses").json()) == 1


def test_only_managers_may_request(api_factory):
    api, run_id = _review_run(api_factory)
    for who in ("business", "expert", "compliance", "admin"):
        resp = api.client.post(f"/runs/{run_id}/recovery-analysis", headers=api.as_(who))
        assert resp.status_code == 403, who
    assert api.client.post(f"/runs/{run_id}/recovery-analysis").status_code == 401
    assert api.get(f"/runs/{run_id}/recovery-analyses").json() == []


def test_wrong_state_unknown_run_and_rate_limit(api_factory):
    api = api_factory("DEMO-001", sub="ok")
    run_id = api.submit("DEMO-001").json()["run_id"]  # awaiting approval
    resp = api.client.post(f"/runs/{run_id}/recovery-analysis", headers=api.as_("manager"))
    assert resp.status_code == 409 and resp.json()["error_code"] == "conflict"
    missing = "00000000-0000-4000-8000-000000000000"
    assert api.client.post(f"/runs/{missing}/recovery-analysis", headers=api.as_("manager")).status_code == 404
    assert api.get(f"/runs/{missing}/recovery-analyses").status_code == 404

    api2, review_id = _review_run(api_factory)
    api2.llm.script = [good_assessment(api2.repos)]
    assert api2.client.post(f"/runs/{review_id}/recovery-analysis", headers=api2.as_("manager")).status_code == 201
    too_soon = api2.client.post(f"/runs/{review_id}/recovery-analysis", headers=api2.as_("manager"))
    assert too_soon.status_code == 429 and too_soon.json()["error_code"] == "rate_limited"
