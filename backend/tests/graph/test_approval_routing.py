"""Manager approval: genuine interrupt/resume, approve / reject / request_changes routing, and the
pre-resume validation that keeps an invalid decision from ever reaching the graph."""

from __future__ import annotations

import pytest
from langgraph.types import Command

from graph.errors import RequestRejected
from tests.support.graph import EXPERT, MANAGER, RATIONALE, proposals_payload

SHORT_ON_STOCK = [{"use_on_hand_units": 200, "actions": [
    {"supplier_id": "SUP-BRIGHTON", "item_id": "ITEM-VALVE-200", "quantity": 600, "logistics_option_id": "LOG-ROAD-01"}]}]


@pytest.fixture()
def paused(world_factory):
    w = world_factory(None)
    w.llm.default = proposals_payload(w.picker, "DEMO-001", extra=SHORT_ON_STOCK)  # G1, G2 feasible + one infeasible
    snap = w.start("DEMO-001")
    assert snap.status == "awaiting_approval"
    return w, snap


def infeasible_id(w, snap):
    return next(s["scenario_id"] for s in snap.values["scenarios"] if s["validation_status"] == "infeasible")


def test_reject_routes_to_manual_review_and_never_selects(paused):
    w, snap = paused
    after = w.runner.decide(snap.run_id, actor_id=MANAGER, decision="reject", rationale=RATIONALE)
    assert after.status == "manual_review" and after.pending["reason_code"] == "manager_rejected"
    assert w.repos.decisions.get_selection(snap.run_id) is None and after.values["selected_scenario_id"] is None
    assert [d.decision.value for d in w.repos.decisions.list_decisions(snap.run_id)] == ["reject"]
    assert after.pending["allowed_actions"] == ["regenerate", "close", "escalate"]


def test_request_changes_regenerates_with_comments_then_exhausts_the_budget(paused):
    w, snap = paused
    comments = "Prefer road freight and keep within USD 40k."
    second = w.runner.decide(snap.run_id, actor_id=MANAGER, decision="request_changes", rationale=comments)
    assert second.status == "awaiting_approval" and second.pending["attempt_in_budget"] == 2
    assert second.pending["interrupt_id"].endswith(":approval:2")
    attempts = w.repos.generation.list_attempts(snap.run_id)
    assert (attempts[1].trigger.value, attempts[1].trigger_decision_seq) == ("manager_request_changes", 1)
    assert attempts[1].feedback[-1]["manager_comments"] == comments
    assert comments in w.llm.calls[1]["messages"][-1]["content"]
    assert set(second.pending["feasible_scenario_ids"]).isdisjoint(snap.pending["feasible_scenario_ids"])

    third = w.runner.decide(snap.run_id, actor_id=MANAGER, decision="request_changes", rationale=comments)
    assert third.status == "manual_review" and third.pending["reason_code"] == "request_changes_budget_exhausted"
    assert len(w.llm.calls) == 2  # the budget (2 attempts) is spent; no third call


def test_approval_rejected_before_resume_for_invalid_requests(paused, world_factory):
    w, snap = paused
    run = snap.run_id
    feasible = snap.pending["feasible_scenario_ids"][0]
    cases = [
        (dict(actor_id=MANAGER, decision="approve", scenario_id=infeasible_id(w, snap), rationale=RATIONALE), 409),
        (dict(actor_id=MANAGER, decision="approve", scenario_id=None, rationale=RATIONALE), 409),
        (dict(actor_id=MANAGER, decision="approve", scenario_id=feasible, rationale="ok"), 422),
        (dict(actor_id=MANAGER, decision="select", scenario_id=feasible, rationale=RATIONALE), 422),
        (dict(actor_id=MANAGER, decision="reject", scenario_id=feasible, rationale=RATIONALE), 422),
        (dict(actor_id=EXPERT, decision="approve", scenario_id=feasible, rationale=RATIONALE), 403),
        (dict(actor_id="U-MGR-02", decision="approve", scenario_id=feasible, rationale=RATIONALE), 401),
        (dict(actor_id="U-NOBODY", decision="approve", scenario_id=feasible, rationale=RATIONALE), 401),
    ]
    for kwargs, status in cases:
        with pytest.raises(RequestRejected) as exc:
            w.runner.decide(run, **kwargs)
        assert exc.value.status == status, kwargs
    with pytest.raises(RequestRejected) as exc:
        w.runner.review(run, actor_id=MANAGER, action="close", rationale=RATIONALE)
    assert exc.value.status == 409
    with pytest.raises(RequestRejected) as exc:
        w.runner.decide("00000000-0000-4000-8000-000000000000", actor_id=MANAGER, decision="reject",
                        rationale=RATIONALE)
    assert exc.value.status == 404
    # nothing was written and the run is still paused at the same interrupt
    assert w.count("manager_decisions", run) == 0 and w.runner.snapshot(run).pending == snap.pending


def test_scenarios_of_another_run_or_a_previous_attempt_cannot_be_approved(paused):
    w, snap = paused
    other = w.start("DEMO-001", reference="DEMO-001-OTHER")  # same signal, another case reference
    with pytest.raises(RequestRejected) as exc:
        w.runner.decide(snap.run_id, actor_id=MANAGER, decision="approve",
                        scenario_id=other.pending["feasible_scenario_ids"][0], rationale=RATIONALE)
    assert exc.value.status == 409
    w.runner.decide(snap.run_id, actor_id=MANAGER, decision="request_changes", rationale=RATIONALE)
    with pytest.raises(RequestRejected) as exc:
        w.runner.decide(snap.run_id, actor_id=MANAGER, decision="approve",
                        scenario_id=snap.pending["feasible_scenario_ids"][0], rationale=RATIONALE)
    assert exc.value.status == 409


def test_resume_that_bypasses_the_runner_is_still_refused_by_the_node(paused):
    w, snap = paused
    bad = {"decision": "approve", "scenario_id": infeasible_id(w, snap), "rationale": RATIONALE,
           "actor_id": MANAGER, "interrupt_id": snap.pending["interrupt_id"]}
    w.runner.graph.invoke(Command(resume=bad), w.runner.config(snap.run_id))
    after = w.runner.snapshot(snap.run_id)
    assert after.status == "failed" and after.values["error"]["code"] == "INVALID_APPROVAL"
    assert w.repos.decisions.get_selection(snap.run_id) is None and w.count("reports", snap.run_id) == 0


def test_second_submission_after_resolution_is_rejected(paused):
    w, snap = paused
    sid = snap.pending["feasible_scenario_ids"][0]
    w.runner.decide(snap.run_id, actor_id=MANAGER, decision="approve", scenario_id=sid, rationale=RATIONALE)
    with pytest.raises(RequestRejected) as exc:
        w.runner.decide(snap.run_id, actor_id=MANAGER, decision="approve", scenario_id=sid, rationale=RATIONALE)
    assert exc.value.status == 409
    assert w.count("manager_decisions", snap.run_id) == 1 and w.count("reports", snap.run_id) == 1
