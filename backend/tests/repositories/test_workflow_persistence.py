"""End-to-end persistence through the repositories: approval, manual review, replays,
atomic rollback and restart. No graph or business logic is involved."""

from __future__ import annotations

import pytest

from models.domain import GenerationBudget, ReviewConsultation
from models.enums import (
    ApprovalDecision,
    BudgetGrant,
    CheckName,
    GenerationOutcome,
    ManualReviewAction,
    NodeName,
    ScenarioValidationStatus,
    WorkflowStatus,
)
from persistence.database import Database
from persistence.errors import ConflictingWriteError, ConstraintViolationError
from persistence.repositories import Repositories, WriteResult


def complete_run(flow) -> tuple[str, str]:
    r = flow.repos
    run_id = flow.new_run()
    r.evidence.record_retrieval(*flow.evidence(run_id))
    sids = flow.to_awaiting(run_id)
    d = flow.approval(run_id, ApprovalDecision.APPROVE, sids[0])
    r.decisions.record_approval(d)
    r.runs.transition_status(run_id, WorkflowStatus.IN_PROGRESS, current_node=NodeName.REPORTING)
    r.reports.save_report(flow.report(run_id, sids[0], d.decision_seq))
    r.runs.transition_status(run_id, WorkflowStatus.COMPLETED)
    return run_id, sids[0]


def test_happy_path_and_history(flow):
    run_id, selected = complete_run(flow)
    r = flow.repos
    assert r.runs.get_run(run_id).status == WorkflowStatus.COMPLETED
    assert r.decisions.get_selection(run_id).scenario_id == selected
    assert r.reports.get_report(run_id).selected_scenario_id == selected
    assert r.scenarios.feasible_scenario_ids(run_id, 1, 1) == [f"{run_id}:b1:a1:s0", f"{run_id}:b1:a1:s1"]
    assert len(r.scenarios.list_constraint_results(selected)) == 4
    assert r.scenarios.list_cited_chunks(selected) == sorted(["SUP-CONTRACT:v2:alt:c0", "SOP-DISRUPTION:v1:std:c0"])
    assert r.scenarios.get_scenario(selected).actions[0].supplier_id == "S2"
    assert r.evidence.latest_retrieval_round(run_id) == 1
    assert r.evidence.list_evidence(run_id, 1)[0].doc_name == "Sup-Contract"
    history = r.audit.get_history(run_id)
    assert [d.decision.value for d in history.decisions] == ["approve"]
    assert history.decisions[0].actor_id == "mgr1" and history.decisions[0].rationale
    assert len(history.attempts) == 1 and history.disruption.case_id == "DEMO-001"


def test_every_step_replayed_with_new_timestamps_is_a_no_op(flow):
    run_id, selected = complete_run(flow)
    r = flow.repos
    counts_before = r.audit.get_history(run_id)
    ev, asm = flow.evidence(run_id)
    r.evidence.record_retrieval(ev, asm)
    assert r.generation.start_attempt(flow.attempt(run_id)) == WriteResult.ALREADY_PRESENT
    assert r.scenarios.add_scenarios([flow.scenario(run_id, 1, 1, 0)]) == [WriteResult.ALREADY_PRESENT]
    assert r.scenarios.record_validation(selected, flow.results(selected), flow.checks(selected),
                                         evidence_supported=True, validated_at=flow.clock()) == \
        ScenarioValidationStatus.FEASIBLE
    d = r.decisions.list_decisions(run_id)[0]
    assert r.decisions.record_approval(d.model_copy(update={"decided_at": flow.clock()})) == WriteResult.ALREADY_PRESENT
    assert r.reports.save_report(flow.report(run_id, selected, d.decision_seq)) == WriteResult.ALREADY_PRESENT
    after = r.audit.get_history(run_id)
    assert (len(after.decisions), len(after.attempts), len(after.budgets)) == \
        (len(counts_before.decisions), len(counts_before.attempts), len(counts_before.budgets))
    assert len(r.evidence.list_evidence(run_id)) == 1


def test_conflicting_replays_rejected(flow):
    run_id, selected = complete_run(flow)
    r = flow.repos
    d = r.decisions.list_decisions(run_id)[0]
    with pytest.raises(ConflictingWriteError):
        r.decisions.record_approval(d.model_copy(update={"rationale": "A different justification text."}))
    with pytest.raises(ConflictingWriteError):
        r.reports.save_report(flow.report(run_id, selected, d.decision_seq).model_copy(update={"report": {"x": 1}}))
    with pytest.raises(ConflictingWriteError):
        r.scenarios.record_validation(selected, flow.results(selected, failing=(CheckName.STOCK,)),
                                      flow.checks(selected), evidence_supported=True, validated_at=flow.clock())


def test_validation_status_is_derived_never_passed(flow):
    run_id = flow.new_run()
    sids = flow.generate(run_id, n=3, failing_idx=(2,))
    statuses = [flow.repos.scenarios.get_scenario(s).validation_status for s in sids]
    assert statuses == [ScenarioValidationStatus.FEASIBLE] * 2 + [ScenarioValidationStatus.INFEASIBLE]
    with pytest.raises(ValueError):  # contradictory input refused before touching the DB
        flow.repos.scenarios.record_validation(sids[0], flow.results(sids[0]), flow.checks(sids[0], ok=False),
                                               evidence_supported=True, validated_at=flow.clock())


def test_request_changes_never_selects(flow):
    run_id = flow.new_run()
    sids = flow.to_awaiting(run_id)
    flow.repos.decisions.record_approval(flow.approval(run_id, ApprovalDecision.REQUEST_CHANGES, sids[0]))
    assert flow.repos.decisions.get_selection(run_id) is None


def test_failed_approval_is_atomic(flow):
    run_id = flow.new_run()
    sids = flow.generate(run_id, n=3, failing_idx=(2,))
    run = flow.repos.runs.get_run(run_id)
    from models.domain import Comparison

    flow.repos.scenarios.record_comparison(Comparison(
        run_id=run_id, budget_seq=run.budget_seq, attempt_in_budget=run.attempt_in_budget,
        ranking=({"scenario_id": sids[0], "rank": 1}, {"scenario_id": sids[1], "rank": 2}),
        rationale=(), weights={}, created_at=flow.clock()))
    flow.repos.runs.transition_status(run_id, WorkflowStatus.AWAITING_APPROVAL)
    with pytest.raises(ConstraintViolationError):
        flow.repos.decisions.record_approval(flow.approval(run_id, ApprovalDecision.APPROVE, sids[2]))  # infeasible
    assert flow.repos.decisions.list_decisions(run_id) == []
    assert flow.repos.decisions.get_selection(run_id) is None


def test_add_scenarios_batch_rolls_back_on_failure(flow):
    run_id = flow.new_run()
    flow.repos.generation.start_attempt(flow.attempt(run_id))
    good = flow.scenario(run_id, 1, 1, 0)
    bad = flow.scenario(run_id, 1, 1, 1).model_copy(update={"actions": (
        good.actions[0].model_copy(update={"supplier_id": "S-UNKNOWN"}),)})  # FK violation
    with pytest.raises(ConstraintViolationError):
        flow.repos.scenarios.add_scenarios([good, bad])
    assert flow.repos.scenarios.list_scenarios(run_id, 1, 1) == []


def test_attempt_outcome_recorded_once(flow):
    run_id = flow.new_run()
    flow.repos.generation.start_attempt(flow.attempt(run_id))
    g = flow.repos.generation
    assert g.record_attempt_outcome(run_id, 1, 1, GenerationOutcome.RATE_LIMITED, rate_limit_429_count=1,
                                    rate_limit_wait_ms=0, rate_limit_headers={"retry-after": "60"}) is True
    assert g.record_attempt_outcome(run_id, 1, 1, GenerationOutcome.RATE_LIMITED) is False
    with pytest.raises(ConflictingWriteError):
        g.record_attempt_outcome(run_id, 1, 1, GenerationOutcome.SCENARIOS_GENERATED)
    attempt = g.list_attempts(run_id)[0]
    assert attempt.rate_limit_headers == {"retry-after": "60"} and attempt.outcome == GenerationOutcome.RATE_LIMITED
    with pytest.raises(ValueError):
        g.record_attempt_outcome(run_id, 1, 1, GenerationOutcome.RATE_LIMITED, api_key="x")


# ---- manual review -------------------------------------------------------------------------
def to_review(flow):
    run_id = flow.new_run()
    flow.repos.runs.transition_status(run_id, WorkflowStatus.MANUAL_REVIEW, current_node=NodeName.MANUAL_REVIEW)
    case = flow.review_case(run_id)
    flow.repos.decisions.open_review_case(case)
    return run_id, case


def test_manual_review_regenerate_grants_budget_atomically(flow):
    run_id, case = to_review(flow)
    r = flow.repos
    assert r.decisions.open_review_case(case.model_copy(update={"opened_at": flow.clock()})) == WriteResult.ALREADY_PRESENT
    d = flow.review_decision(run_id, case.review_seq, ManualReviewAction.REGENERATE)
    budget = GenerationBudget(run_id=run_id, budget_seq=2, max_attempts=2, granted_by=BudgetGrant.MANUAL_REVIEW_RETRY,
                              granted_by_decision_seq=d.decision_seq, granted_at=flow.clock())
    r.decisions.record_manual_review_outcome(d, resolved_at=flow.clock(), new_budget=budget)
    assert r.decisions.get_open_review_case(run_id) is None
    assert [b.budget_seq for b in r.generation.list_budgets(run_id)] == [1, 2]
    # Replay after restart: identical -> no-op.
    assert r.decisions.record_manual_review_outcome(d.model_copy(update={"decided_at": flow.clock()}),
                                                    resolved_at=flow.clock(), new_budget=budget) == \
        WriteResult.ALREADY_PRESENT
    assert len(r.decisions.list_decisions(run_id)) == 1


def test_manual_review_outcome_validates_budget_pairing(flow):
    run_id, case = to_review(flow)
    close = flow.review_decision(run_id, case.review_seq, ManualReviewAction.CLOSE)
    with pytest.raises(ValueError):
        flow.repos.decisions.record_manual_review_outcome(
            close, resolved_at=flow.clock(),
            new_budget=GenerationBudget(run_id=run_id, budget_seq=2, max_attempts=2,
                                        granted_by=BudgetGrant.MANUAL_REVIEW_RETRY,
                                        granted_by_decision_seq=close.decision_seq, granted_at=flow.clock()))
    regen = flow.review_decision(run_id, case.review_seq, ManualReviewAction.REGENERATE)
    with pytest.raises(ValueError):
        flow.repos.decisions.record_manual_review_outcome(regen, resolved_at=flow.clock())


def test_disallowed_review_action_rolls_back(flow):
    run_id = flow.new_run()
    flow.repos.runs.transition_status(run_id, WorkflowStatus.MANUAL_REVIEW)
    case = flow.review_case(run_id, reason="stale_source",
                            allowed=(ManualReviewAction.CLOSE, ManualReviewAction.ESCALATE))
    flow.repos.decisions.open_review_case(case)
    d = flow.review_decision(run_id, 1, ManualReviewAction.RETRY_RETRIEVAL)
    budget = GenerationBudget(run_id=run_id, budget_seq=2, max_attempts=2, granted_by=BudgetGrant.MANUAL_REVIEW_RETRY,
                              granted_by_decision_seq=d.decision_seq, granted_at=flow.clock())
    with pytest.raises(ConstraintViolationError):
        flow.repos.decisions.record_manual_review_outcome(d, resolved_at=flow.clock(), new_budget=budget)
    assert flow.repos.decisions.list_decisions(run_id) == []
    assert flow.repos.decisions.get_open_review_case(run_id) is not None
    assert [b.budget_seq for b in flow.repos.generation.list_budgets(run_id)] == [1]


def test_escalation_persisted_with_identity_reason_and_time(flow):
    run_id, case = to_review(flow)
    d = flow.review_decision(run_id, case.review_seq, ManualReviewAction.ESCALATE)
    flow.repos.decisions.record_manual_review_outcome(d, resolved_at=flow.clock())
    flow.repos.runs.transition_status(run_id, WorkflowStatus.ESCALATED)
    stored = flow.repos.decisions.list_decisions(run_id)[0]
    assert (stored.decision, stored.actor_id) == (ManualReviewAction.ESCALATE, "mgr1")
    assert stored.rationale and stored.decided_at.tzinfo is not None
    assert flow.repos.decisions.get_selection(run_id) is None


def test_domain_expert_consultation_recorded(flow):
    run_id, case = to_review(flow)
    c = ReviewConsultation(run_id=run_id, review_seq=case.review_seq, consulted_user_id="exp1", recorded_by="mgr1",
                           notes="Expert confirms SOP section 4 still applies.", consulted_at=flow.clock())
    assert flow.repos.decisions.record_consultation(c) == WriteResult.INSERTED
    assert flow.repos.decisions.record_consultation(c.model_copy(update={"consulted_at": flow.clock()})) == \
        WriteResult.ALREADY_PRESENT
    assert flow.repos.audit.get_history(run_id).consultations[0].consulted_user_id == "exp1"
    with pytest.raises(ConstraintViolationError):  # a manager is not a domain expert
        flow.repos.decisions.record_consultation(c.model_copy(update={"consulted_user_id": "mgr1"}))
    with pytest.raises(ConstraintViolationError):  # only managers record consultations
        flow.repos.decisions.record_consultation(c.model_copy(update={"consulted_user_id": "exp1",
                                                                      "recorded_by": "biz1", "review_seq": 1,
                                                                      "notes": "Different note recorded here."}))


def test_consultation_never_counts_as_a_decision(flow):
    run_id, case = to_review(flow)
    flow.repos.decisions.record_consultation(ReviewConsultation(
        run_id=run_id, review_seq=1, consulted_user_id="exp1", recorded_by="mgr1",
        notes="Advisory input only, no decision.", consulted_at=flow.clock()))
    assert flow.repos.decisions.list_decisions(run_id) == []
    with pytest.raises(ConstraintViolationError):
        flow.repos.runs.transition_status(run_id, WorkflowStatus.CLOSED)


# ---- restart -----------------------------------------------------------------------------------
def test_state_survives_restart_and_replay_is_recognised(flow, db_path, db):
    run_id = flow.new_run()
    sids = flow.to_awaiting(run_id)
    decision = flow.approval(run_id, ApprovalDecision.APPROVE, sids[1])
    flow.repos.decisions.record_approval(decision)
    db.close()  # simulated application stop

    reopened = Database.open(db_path)
    try:
        repos = Repositories.create(reopened)
        assert repos.runs.get_run(run_id).status == WorkflowStatus.AWAITING_APPROVAL
        assert repos.decisions.get_selection(run_id).scenario_id == sids[1]
        # The resumed node writes its decision again after restart: no duplicate.
        assert repos.decisions.record_approval(decision.model_copy(update={"decided_at": flow.clock()})) == \
            WriteResult.ALREADY_PRESENT
        assert len(repos.decisions.list_decisions(run_id)) == 1
        assert repos.decisions.get_decision_by_interrupt(run_id, decision.interrupt_id) == decision
    finally:
        reopened.close()
