"""Mandatory: checkpoint restart and idempotency around interrupts (plan §6.1, §12).

A "restart" closes the application database, the checkpoint connection and the compiled graph, then
reopens all of them on the same files, as a new process would.
"""

from __future__ import annotations

import pytest

from graph.errors import RequestRejected
from tests.support.graph import MANAGER, RATIONALE

TABLES = ("workflow_runs", "disruptions", "node_events", "run_errors", "retrieved_evidence", "evidence_assessments",
          "generation_budgets", "generation_attempts", "response_scenarios", "scenario_actions", "constraint_results",
          "evidence_checks", "scenario_evidence", "comparisons", "manual_review_cases", "manager_decisions",
          "scenario_selections", "reports")


def counts(w, run_id):
    return {t: w.count(t, run_id) for t in TABLES}


def approve_first(w, snap):
    return w.runner.decide(snap.run_id, actor_id=MANAGER, decision="approve",
                           scenario_id=snap.pending["feasible_scenario_ids"][0], rationale=RATIONALE)


def test_restart_at_approval_then_resume_matches_an_uninterrupted_run(world_factory):
    control = world_factory("DEMO-001", sub="control")
    c_snap = control.start("DEMO-001")
    c_done = approve_first(control, c_snap)

    w = world_factory("DEMO-001", sub="restart")
    snap = w.start("DEMO-001")
    w.restart()
    resumed = w.runner.snapshot(snap.run_id)
    assert resumed.status == "awaiting_approval" and resumed.pending == snap.pending  # same interrupt after restart
    done = approve_first(w, resumed)
    assert done.status == "completed" == c_done.status
    assert counts(w, snap.run_id) == counts(control, c_snap.run_id)
    assert counts(w, snap.run_id)["manager_decisions"] == 1 and counts(w, snap.run_id)["reports"] == 1
    approval_events = [e for e in w.repos.audit.list_node_events(snap.run_id) if e.node.value == "manager_approval"]
    assert len(approval_events) == 1 and approval_events[0].status.value == "succeeded"  # re-executed node, one row
    assert len(w.llm.calls) == 1  # resuming never repeats generation


def test_restart_at_manual_review_then_resume(world_factory):
    w = world_factory("DEMO-005")
    snap = w.start("DEMO-005")
    before = counts(w, snap.run_id)
    w.restart()
    resumed = w.runner.snapshot(snap.run_id)
    assert resumed.status == "manual_review" and resumed.pending["interrupt_id"] == snap.pending["interrupt_id"]
    assert counts(w, snap.run_id) == before  # reopening writes nothing
    after = w.runner.review(snap.run_id, actor_id=MANAGER, action="regenerate", rationale=RATIONALE)
    assert after.status == "manual_review" and after.pending["review_seq"] == 2
    assert w.count("manual_review_cases", snap.run_id) == 2 and w.count("manager_decisions", snap.run_id) == 1
    w.restart()
    closed = w.runner.review(snap.run_id, actor_id=MANAGER, action="close", rationale=RATIONALE)
    assert closed.status == "closed"
    review_events = [e for e in w.repos.audit.list_node_events(snap.run_id) if e.node.value == "manual_review"]
    assert len(review_events) == 2  # one row per review pause, despite re-execution on each resume


def test_crash_after_the_decision_write_is_recovered_without_duplicates(world_factory, monkeypatch):
    w = world_factory("DEMO-001")
    snap = w.start("DEMO-001")
    sid = snap.pending["feasible_scenario_ids"][0]
    real = w.repos.runs.transition_status

    def crash(run_id, to_status, **kw):  # process dies after record_approval, before the run moves on
        if to_status.value == "in_progress":
            raise KeyboardInterrupt("simulated crash")
        return real(run_id, to_status, **kw)

    monkeypatch.setattr(w.repos.runs, "transition_status", crash)
    with pytest.raises(KeyboardInterrupt):
        w.runner.decide(snap.run_id, actor_id=MANAGER, decision="approve", scenario_id=sid, rationale=RATIONALE)
    monkeypatch.undo()
    assert w.count("manager_decisions", snap.run_id) == 1 and w.count("scenario_selections", snap.run_id) == 1
    w.restart()
    still = w.runner.snapshot(snap.run_id)
    assert still.pending and still.pending["interrupt_id"] == snap.pending["interrupt_id"]  # checkpoint did not advance
    with pytest.raises(RequestRejected) as exc:  # a different decision cannot overwrite the recorded one
        w.runner.decide(snap.run_id, actor_id=MANAGER, decision="reject", rationale=RATIONALE)
    assert exc.value.status == 409
    done = w.runner.decide(snap.run_id, actor_id=MANAGER, decision="approve", scenario_id=sid, rationale=RATIONALE)
    assert done.status == "completed"
    assert (w.count("manager_decisions", snap.run_id), w.count("scenario_selections", snap.run_id),
            w.count("reports", snap.run_id)) == (1, 1, 1)


def test_crash_after_a_review_decision_is_recovered_without_duplicates(world_factory, monkeypatch):
    w = world_factory("DEMO-002")
    snap = w.start("DEMO-002")
    real = w.repos.runs.transition_status

    def crash(run_id, to_status, **kw):
        if to_status.value == "in_progress":
            raise KeyboardInterrupt("simulated crash")
        return real(run_id, to_status, **kw)

    monkeypatch.setattr(w.repos.runs, "transition_status", crash)
    with pytest.raises(KeyboardInterrupt):
        w.runner.review(snap.run_id, actor_id=MANAGER, action="regenerate", rationale=RATIONALE)
    monkeypatch.undo()
    w.restart()
    after = w.runner.review(snap.run_id, actor_id=MANAGER, action="regenerate", rationale=RATIONALE)
    assert after.pending["review_seq"] == 2
    assert w.count("manager_decisions", snap.run_id) == 1 and w.count("generation_budgets", snap.run_id) == 2
    assert [b.budget_seq for b in w.repos.generation.list_budgets(snap.run_id)] == [1, 2]


def test_replaying_a_resume_after_completion_writes_nothing(world_factory):
    w = world_factory("DEMO-001")
    snap = w.start("DEMO-001")
    approve_first(w, snap)
    before = counts(w, snap.run_id)
    with pytest.raises(RequestRejected):
        approve_first(w, snap)
    w.restart()
    with pytest.raises(RequestRejected):
        approve_first(w, snap)
    assert counts(w, snap.run_id) == before


def test_several_runs_of_the_same_disruption_are_independent(world_factory):
    # The same disruption data under two case references gives two independent runs. (One reference cannot have
    # two active runs: see tests/graph/test_duplicate_case_reference.py.)
    w = world_factory("DEMO-001")
    a, b = w.start("DEMO-001"), w.start("DEMO-001", reference="DEMO-001-SECOND")
    assert a.run_id != b.run_id
    approve_first(w, a)
    assert w.runner.snapshot(b.run_id).status == "awaiting_approval"
    assert {r.run_id for r in w.repos.runs.list_runs_for_case("DEMO-001")} == {a.run_id}
    assert {r.run_id for r in w.repos.runs.list_runs_for_case("DEMO-001-SECOND")} == {b.run_id}
