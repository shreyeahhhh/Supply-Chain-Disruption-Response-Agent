"""Database-enforced workflow rules: status machine, approval, selection, reporting,
manual review and escalation. Each rule is tested at the DB level, independent of
application code."""

from __future__ import annotations

import sqlite3

import pytest

from models.domain import ScenarioSelection, to_db_row
from models.enums import ApprovalDecision, CheckName, ManualReviewAction, ManualReviewReason, ScenarioValidationStatus

DB_ERR = (sqlite3.IntegrityError, sqlite3.DatabaseError)


def insert(conn, table, row, on_conflict=None):
    cols = ", ".join(row)
    params = ", ".join(f":{c}" for c in row)
    suffix = " ON CONFLICT DO NOTHING" if on_conflict == "nothing" else ""
    conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({params}){suffix}", row)


def count(conn, table, where="1=1", params=()):
    return conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", params).fetchone()[0]


# ---- happy path ------------------------------------------------------------------
def test_full_happy_path_through_all_db_states(b):
    run_id = b.new_run()
    selected = b.approve_and_report(run_id)
    r = b.run(run_id)
    assert r["status"] == "completed"
    assert count(b.conn, "scenario_selections", "run_id = ? AND scenario_id = ?", (run_id, selected)) == 1
    d = b.conn.execute("SELECT * FROM manager_decisions WHERE run_id = ?", (run_id,)).fetchone()
    assert (d["decision"], d["actor_id"]) == ("approve", "mgr1")
    assert len(d["rationale"]) >= 10 and d["decided_at"]  # approver identity, rationale, timestamp preserved
    assert b.conn.execute("PRAGMA foreign_key_check").fetchall() == []


# ---- status machine ------------------------------------------------------------------
def test_new_run_must_start_in_progress(b):
    run_id = b.new_run()
    assert b.run(run_id)["status"] == "in_progress"
    bad = dict(b.run(run_id))
    bad["run_id"] = "2c4e28ba-2fa1-41d2-883f-0016d3cca427"
    bad["status"] = "awaiting_approval"
    with pytest.raises(DB_ERR, match="must start in_progress"):
        insert(b.conn, "workflow_runs", bad)


@pytest.mark.parametrize("target", ["closed", "escalated"])
def test_in_progress_cannot_jump_to_review_outcomes(b, target):
    run_id = b.new_run()
    with pytest.raises(DB_ERR, match="invalid workflow status transition"):
        b.set_run(run_id, status=target)


def test_terminal_runs_are_immutable(b):
    run_id = b.new_run()
    b.approve_and_report(run_id)
    with pytest.raises(DB_ERR, match="terminal runs are immutable|invalid workflow status transition"):
        b.set_run(run_id, status="in_progress")
    with pytest.raises(DB_ERR, match="terminal runs are immutable"):
        b.set_run(run_id, current_node="reporting")


def test_completed_requires_report(b):
    run_id = b.new_run()
    with pytest.raises(DB_ERR, match="report exists"):
        b.set_run(run_id, status="completed")


def test_awaiting_approval_requires_two_feasible_and_comparison(b):
    run_id = b.new_run()
    budget, attempt = b.start_attempt(run_id)
    sid = b.add_scenario(run_id, budget, attempt, 0)
    b.record_checks(sid)
    b.validate(sid, ScenarioValidationStatus.FEASIBLE)
    with pytest.raises(DB_ERR, match="at least two feasible"):
        b.set_run(run_id, status="awaiting_approval")


def test_awaiting_approval_counts_only_current_attempt(b):
    run_id = b.new_run()
    sids = b.feasible_scenarios(run_id)  # attempt 1: two feasible
    b.compare(run_id, sids)
    b.start_attempt(run_id)  # attempt 2: nothing feasible yet
    with pytest.raises(DB_ERR, match="at least two feasible"):
        b.set_run(run_id, status="awaiting_approval")


def test_counters_cannot_move_backwards_or_exceed_limits(b):
    run_id = b.new_run(max_attempts=2)
    b.start_attempt(run_id)
    with pytest.raises(DB_ERR, match="backwards"):
        b.set_run(run_id, total_generation_attempts=0)
    with pytest.raises(DB_ERR):
        b.set_run(run_id, attempt_in_budget=3)  # CHECK attempt_in_budget <= max


def test_generation_attempt_beyond_budget_is_rejected(b):
    run_id = b.new_run(max_attempts=2)
    b.start_attempt(run_id)
    b.start_attempt(run_id)
    with pytest.raises(DB_ERR):
        b.start_attempt(run_id)
    assert count(b.conn, "generation_attempts", "run_id = ?", (run_id,)) == 2


# ---- approval decisions ---------------------------------------------------------------
def test_approve_requires_awaiting_approval(b):
    run_id = b.new_run()
    sids = b.feasible_scenarios(run_id)
    with pytest.raises(DB_ERR, match="awaiting approval"):
        b.approval_decision(run_id, ApprovalDecision.APPROVE, sids[0])


def test_cannot_approve_infeasible_scenario(b):
    run_id = b.new_run()
    budget, attempt = b.start_attempt(run_id)
    good = []
    for idx in range(2):
        sid = b.add_scenario(run_id, budget, attempt, idx)
        b.record_checks(sid)
        b.validate(sid, ScenarioValidationStatus.FEASIBLE)
        good.append(sid)
    bad = b.add_scenario(run_id, budget, attempt, 2)
    b.record_checks(bad, failing=(CheckName.SPEND_LIMIT,))
    b.validate(bad, ScenarioValidationStatus.INFEASIBLE)
    b.compare(run_id, good)
    b.set_run(run_id, status="awaiting_approval")
    with pytest.raises(DB_ERR, match="only a feasible scenario can be approved"):
        b.approval_decision(run_id, ApprovalDecision.APPROVE, bad)


def test_cannot_approve_scenario_of_another_run(b):
    run_a, run_b = b.new_run(), b.new_run()
    sids_a = b.to_awaiting(run_a)
    b.to_awaiting(run_b)
    with pytest.raises(DB_ERR, match="does not belong to this run"):
        b.approval_decision(run_b, ApprovalDecision.APPROVE, sids_a[0])


def test_cannot_approve_scenario_from_previous_attempt(b):
    run_id = b.new_run()
    old = b.to_awaiting(run_id)
    b.approval_decision(run_id, ApprovalDecision.REQUEST_CHANGES, None)
    b.set_run(run_id, status="in_progress")
    budget, attempt = b.start_attempt(run_id, trigger="manager_request_changes", decision_seq=1)
    new = []
    for idx in range(2):
        sid = b.add_scenario(run_id, budget, attempt, idx)
        b.record_checks(sid)
        b.validate(sid, ScenarioValidationStatus.FEASIBLE)
        new.append(sid)
    b.compare(run_id, new)
    b.set_run(run_id, status="awaiting_approval")
    with pytest.raises(DB_ERR, match="does not belong to this run and attempt"):
        b.approval_decision(run_id, ApprovalDecision.APPROVE, old[0])
    b.approval_decision(run_id, ApprovalDecision.APPROVE, new[1])  # current attempt is fine


@pytest.mark.parametrize("actor", ["biz1", "exp1", "mgr_off", "nobody"])
def test_only_active_managers_decide(b, actor):
    run_id = b.new_run()
    sids = b.to_awaiting(run_id)
    with pytest.raises(DB_ERR):
        b.approval_decision(run_id, ApprovalDecision.APPROVE, sids[0], actor=actor)


def test_short_rationale_rejected_by_database(b):
    run_id = b.new_run()
    b.to_awaiting(run_id)
    d = b.approval_decision(run_id, ApprovalDecision.REJECT, None)  # valid baseline
    bad = dict(to_db_row(d), decision_seq=2, interrupt_id=d.interrupt_id + "-x", rationale="too short")
    with pytest.raises(DB_ERR):
        insert(b.conn, "manager_decisions", bad)


def test_decisions_are_immutable(b):
    run_id = b.new_run()
    sids = b.to_awaiting(run_id)
    b.approval_decision(run_id, ApprovalDecision.APPROVE, sids[0])
    with pytest.raises(DB_ERR, match="immutable"):
        b.conn.execute("UPDATE manager_decisions SET decision = 'reject' WHERE run_id = ?", (run_id,))
    with pytest.raises(DB_ERR, match="immutable"):
        b.conn.execute("DELETE FROM manager_decisions WHERE run_id = ?", (run_id,))


def test_leaving_approval_requires_matching_decision(b):
    run_id = b.new_run()
    b.to_awaiting(run_id)
    with pytest.raises(DB_ERR, match="approve or request_changes"):
        b.set_run(run_id, status="in_progress")
    with pytest.raises(DB_ERR, match="reject or request_changes"):
        b.set_run(run_id, status="manual_review")


def test_rejection_routes_to_manual_review(b):
    run_id = b.new_run()
    b.to_awaiting(run_id)
    b.approval_decision(run_id, ApprovalDecision.REJECT, None)
    with pytest.raises(DB_ERR, match="approve or request_changes"):
        b.set_run(run_id, status="in_progress")  # reject cannot resume generation directly
    b.set_run(run_id, status="manual_review")
    assert b.run(run_id)["status"] == "manual_review"


# ---- selection (separate from feasibility and comparison) -------------------------------
def test_selection_requires_approve_decision(b):
    run_id = b.new_run()
    sids = b.to_awaiting(run_id)
    d = b.approval_decision(run_id, ApprovalDecision.REQUEST_CHANGES, sids[0])
    with pytest.raises(DB_ERR, match="approve decision"):
        insert(b.conn, "scenario_selections", to_db_row(ScenarioSelection(
            run_id=run_id, scenario_id=sids[0], approval_decision_seq=d.decision_seq, selected_at=b.tick())))


def test_selection_must_match_approved_scenario(b):
    run_id = b.new_run()
    sids = b.to_awaiting(run_id)
    d = b.approval_decision(run_id, ApprovalDecision.APPROVE, sids[0])
    with pytest.raises(DB_ERR, match="approve decision"):
        insert(b.conn, "scenario_selections", to_db_row(ScenarioSelection(
            run_id=run_id, scenario_id=sids[1], approval_decision_seq=d.decision_seq, selected_at=b.tick())))


def test_feasibility_and_ranking_do_not_select(b):
    run_id = b.new_run()
    b.to_awaiting(run_id)
    assert count(b.conn, "scenario_selections", "run_id = ?", (run_id,)) == 0
    cols = {r[1] for r in b.conn.execute("PRAGMA table_info(response_scenarios)")}
    assert "selected" not in cols
    with pytest.raises(DB_ERR):
        insert(b.conn, "comparisons", {
            "run_id": run_id, "budget_seq": 1, "attempt_in_budget": 2,
            "ranking_json": '[{"scenario_id":"x","selected":true},{"scenario_id":"y"}]',
            "rationale_json": "[]", "weights_json": "{}", "created_at": "2026-12-01T09:00:00+00:00"})


def test_comparison_only_ranks_feasible_scenarios_of_same_attempt(b):
    run_id = b.new_run()
    budget, attempt = b.start_attempt(run_id)
    sid = b.add_scenario(run_id, budget, attempt, 0)
    b.record_checks(sid, failing=(CheckName.STOCK,))
    b.validate(sid, ScenarioValidationStatus.INFEASIBLE)
    sid2 = b.add_scenario(run_id, budget, attempt, 1)
    b.record_checks(sid2)
    b.validate(sid2, ScenarioValidationStatus.FEASIBLE)
    with pytest.raises(DB_ERR, match="only rank feasible"):
        b.compare(run_id, [sid2, sid])


# ---- reporting ---------------------------------------------------------------------------
def test_report_requires_selection(b):
    run_id = b.new_run()
    sids = b.to_awaiting(run_id)
    with pytest.raises(DB_ERR):
        insert(b.conn, "reports", {"run_id": run_id, "selected_scenario_id": sids[0], "approval_decision_seq": 1,
                                   "report_json": "{}", "created_at": "2026-12-01T10:00:00+00:00"})


# ---- manual review and escalation -----------------------------------------------------------
def _to_review(b, reason=ManualReviewReason.INSUFFICIENT_FEASIBLE_SCENARIOS, allowed=None):
    run_id = b.new_run()
    kwargs = {"reason": reason}
    if allowed is not None:
        kwargs["allowed"] = allowed
    return run_id, b.open_review(run_id, **kwargs)


def test_review_case_requires_manual_review_status(b):
    run_id = b.new_run()
    with pytest.raises(DB_ERR, match="manual_review"):
        insert(b.conn, "manual_review_cases", {
            "run_id": run_id, "review_seq": 1, "reason_code": "stale_source", "status": "open",
            "detail_json": None, "allowed_actions_json": '["close","escalate"]',
            "knowledge_fingerprint_at_open": "a" * 64, "opened_at": "2026-12-01T09:00:00+00:00",
            "outcome_decision_seq": None, "resolved_at": None})


def test_evidence_reasons_never_allow_regenerate(b):
    run_id = b.new_run()
    with pytest.raises(DB_ERR, match="regeneration cannot resolve an evidence problem"):
        b.open_review(run_id, reason=ManualReviewReason.STALE_SOURCE,
                      allowed=(ManualReviewAction.REGENERATE, ManualReviewAction.CLOSE, ManualReviewAction.ESCALATE))


def test_close_and_escalate_always_allowed(b):
    run_id = b.new_run()
    b.set_run(run_id, status="manual_review")
    # Bypass the Pydantic layer (which also rejects this) to prove the database enforces it.
    with pytest.raises(DB_ERR, match="close and escalate must always be allowed"):
        insert(b.conn, "manual_review_cases", {
            "run_id": run_id, "review_seq": 1, "reason_code": "manager_rejected", "status": "open",
            "detail_json": None, "allowed_actions_json": '["regenerate","close"]',
            "knowledge_fingerprint_at_open": "a" * 64, "opened_at": "2026-12-01T09:00:00+00:00",
            "outcome_decision_seq": None, "resolved_at": None})


def test_action_outside_allowed_list_is_rejected(b):
    run_id, seq = _to_review(b, reason=ManualReviewReason.INDEX_OUTDATED,
                             allowed=(ManualReviewAction.CLOSE, ManualReviewAction.ESCALATE))
    with pytest.raises(DB_ERR, match="not allowed"):
        b.review_decision(run_id, seq, ManualReviewAction.RETRY_RETRIEVAL)


def test_retry_limit_forces_close_or_escalate(b):
    run_id = b.new_run(max_retries=1)
    seq = b.open_review(run_id)
    d = b.review_decision(run_id, seq, ManualReviewAction.REGENERATE)
    b.resolve_review(run_id, seq, d.decision_seq)
    b.set_run(run_id, status="in_progress", manual_review_retries_used=1, budget_seq=2, attempt_in_budget=0)
    with pytest.raises(DB_ERR, match="retry limit reached"):
        b.open_review(run_id)  # default allowed includes regenerate
    b.open_review(run_id, allowed=(ManualReviewAction.CLOSE, ManualReviewAction.ESCALATE))


def test_escalation_is_persisted_and_blocks_selection_and_report(b):
    run_id, seq = _to_review(b)
    d = b.review_decision(run_id, seq, ManualReviewAction.ESCALATE)
    b.resolve_review(run_id, seq, d.decision_seq)
    b.set_run(run_id, status="escalated")
    row = b.conn.execute("SELECT decision, actor_id, rationale, decided_at FROM manager_decisions "
                         "WHERE run_id = ?", (run_id,)).fetchone()
    assert row["decision"] == "escalate" and row["actor_id"] == "mgr1" and row["rationale"] and row["decided_at"]
    assert b.run(run_id)["status"] == "escalated"
    with pytest.raises(DB_ERR):
        insert(b.conn, "reports", {"run_id": run_id, "selected_scenario_id": "x", "approval_decision_seq": 1,
                                   "report_json": "{}", "created_at": "2026-12-01T10:00:00+00:00"})
    with pytest.raises(DB_ERR, match="terminal|invalid workflow status transition"):
        b.set_run(run_id, status="in_progress")
    assert b.conn.execute("SELECT COUNT(*) FROM scenario_selections WHERE run_id = ?", (run_id,)).fetchone()[0] == 0


def test_leaving_review_requires_matching_decision(b):
    run_id, seq = _to_review(b)
    with pytest.raises(DB_ERR, match="matching reviewer decision"):
        b.set_run(run_id, status="closed")
    b.review_decision(run_id, seq, ManualReviewAction.REGENERATE)
    with pytest.raises(DB_ERR, match="matching reviewer decision"):
        b.set_run(run_id, status="closed")  # decision was regenerate, not close
    b.set_run(run_id, status="in_progress")


def test_review_case_open_to_resolved_only(b):
    run_id, seq = _to_review(b)
    with pytest.raises(DB_ERR, match="reviewer decision"):
        b.resolve_review(run_id, seq, 1)  # no decision yet
    d = b.review_decision(run_id, seq, ManualReviewAction.CLOSE)
    b.resolve_review(run_id, seq, d.decision_seq)
    with pytest.raises(DB_ERR, match="immutable"):
        b.conn.execute("UPDATE manual_review_cases SET status = 'open', outcome_decision_seq = NULL, "
                       "resolved_at = NULL WHERE run_id = ?", (run_id,))


def test_only_one_open_review_case(b):
    run_id, _ = _to_review(b)
    with pytest.raises(DB_ERR):
        b.open_review(run_id)


def test_new_budget_requires_retry_decision(b):
    run_id, seq = _to_review(b)
    with pytest.raises(DB_ERR, match="granted by a manual-review retry"):
        insert(b.conn, "generation_budgets", {"run_id": run_id, "budget_seq": 2, "max_attempts": 2,
                                              "granted_by": "manual_review_retry", "granted_by_decision_seq": 1,
                                              "granted_at": "2026-12-01T10:00:00+00:00"})
    d = b.review_decision(run_id, seq, ManualReviewAction.REGENERATE)
    insert(b.conn, "generation_budgets", {"run_id": run_id, "budget_seq": 2, "max_attempts": 2,
                                          "granted_by": "manual_review_retry", "granted_by_decision_seq": d.decision_seq,
                                          "granted_at": "2026-12-01T10:00:00+00:00"})


def test_selected_run_cannot_enter_manual_review(b):
    run_id = b.new_run()
    sids = b.to_awaiting(run_id)
    d = b.approval_decision(run_id, ApprovalDecision.APPROVE, sids[0])
    insert(b.conn, "scenario_selections", to_db_row(ScenarioSelection(
        run_id=run_id, scenario_id=sids[0], approval_decision_seq=d.decision_seq, selected_at=b.tick())))
    b.set_run(run_id, status="in_progress")
    with pytest.raises(DB_ERR):
        b.set_run(run_id, status="manual_review")
