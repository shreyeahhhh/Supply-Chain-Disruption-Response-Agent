"""Manual review: fresh budgets, retry limits and the hard bound, close/escalate, and correction-gated
retrieval retry (an approved, re-indexed source is required before evidence problems can be retried)."""

from __future__ import annotations

import pytest

from graph.errors import RequestRejected
from persistence.errors import ConstraintViolationError
from tests.support.graph import MANAGER, RATIONALE, add_corrected_sop, proposals_payload


def test_regenerate_grants_fresh_budgets_until_the_retry_limit(world_factory):
    w = world_factory("DEMO-002")
    snap = w.start("DEMO-002")
    for review_seq in (1, 2):
        assert snap.pending["review_seq"] == review_seq
        assert snap.pending["allowed_actions"] == ["regenerate", "close", "escalate"]
        snap = w.runner.review(snap.run_id, actor_id=MANAGER, action="regenerate", rationale=RATIONALE)
    # third review: MAX_MANUAL_REVIEW_RETRIES (2) used -> only close/escalate
    assert snap.pending["review_seq"] == 3 and snap.pending["allowed_actions"] == ["close", "escalate"]
    with pytest.raises(RequestRejected) as exc:
        w.runner.review(snap.run_id, actor_id=MANAGER, action="regenerate", rationale=RATIONALE)
    assert exc.value.status == 409
    run = w.repos.runs.get_run(snap.run_id)
    assert (run.budget_seq, run.total_generation_attempts, run.manual_review_retries_used) == (3, 6, 2)  # hard bound 6
    budgets = w.repos.generation.list_budgets(snap.run_id)
    assert [(b.budget_seq, b.granted_by.value, b.granted_by_decision_seq) for b in budgets] == [
        (1, "initial", None), (2, "manual_review_retry", 1), (3, "manual_review_retry", 2)]
    decisions = w.repos.decisions.list_decisions(snap.run_id)
    assert [(d.decision.value, d.grants_new_budget, d.review_seq) for d in decisions] == [
        ("regenerate", True, 1), ("regenerate", True, 2)]
    triggers = [(a.budget_seq, a.attempt_in_budget, a.trigger.value) for a in w.repos.generation.list_attempts(snap.run_id)]
    assert triggers == [(1, 1, "initial"), (1, 2, "auto_retry_insufficient_feasible"),
                        (2, 1, "manual_review_regenerate"), (2, 2, "auto_retry_insufficient_feasible"),
                        (3, 1, "manual_review_regenerate"), (3, 2, "auto_retry_insufficient_feasible")]
    assert len(w.llm.calls) == 6 and len({c["messages"][-1]["content"] for c in w.llm.calls}) == 6  # new prompts
    closed = w.runner.review(snap.run_id, actor_id=MANAGER, action="close", rationale=RATIONALE)
    assert closed.status == "closed"


@pytest.mark.parametrize("action, status", [("close", "closed"), ("escalate", "escalated")])
def test_close_and_escalate_are_terminal_without_selection_or_report(world_factory, action, status):
    w = world_factory("DEMO-003")
    snap = w.start("DEMO-003")
    done = w.runner.review(snap.run_id, actor_id=MANAGER, action=action, rationale=RATIONALE)
    assert done.status == status and done.pending is None
    case = w.repos.decisions.list_review_cases(snap.run_id)[0]
    assert case.status.value == "resolved" and case.outcome_decision_seq == 1
    decision = w.repos.decisions.list_decisions(snap.run_id)[0]
    assert (decision.decision.value, decision.actor_id, decision.rationale) == (action, MANAGER, RATIONALE)
    assert w.repos.decisions.get_selection(snap.run_id) is None and w.count("reports", snap.run_id) == 0
    with pytest.raises(ConstraintViolationError):  # terminal runs are immutable in the database
        w.repos.runs.update_progress(snap.run_id, current_node=None)


def test_retrieval_retry_needs_an_approved_reindexed_correction(world_factory):
    w = world_factory("DEMO-001")
    snap = w.start("DEMO-006")
    assert snap.pending["reason_code"] == "stale_source" and snap.pending["allowed_actions"] == ["close", "escalate"]
    with pytest.raises(RequestRejected) as exc:
        w.runner.review(snap.run_id, actor_id=MANAGER, action="retry_retrieval", rationale=RATIONALE)
    assert exc.value.status == 409
    # The Domain Expert approves a reviewed SOP version and the administrator re-indexes (during the pause).
    add_corrected_sop(w.pack_manifest)
    w.ingest()
    assert w.runner.allowed_review_actions(snap.run_id) == ["retry_retrieval", "close", "escalate"]
    after = w.runner.review(snap.run_id, actor_id=MANAGER, action="retry_retrieval", rationale=RATIONALE)
    assert after.status == "awaiting_approval" and after.values["retrieval_round"] == 2
    attempt = w.repos.generation.list_attempts(snap.run_id)[0]
    assert (attempt.budget_seq, attempt.trigger.value, attempt.trigger_decision_seq) == (
        2, "manual_review_retry_retrieval", 1)
    sid = after.pending["feasible_scenario_ids"][0]
    done = w.runner.decide(snap.run_id, actor_id=MANAGER, decision="approve", scenario_id=sid, rationale=RATIONALE)
    cited = {c["doc_id"] + ":v" + str(c["version"]) for a in done.values["final_report"]["selected_scenario"]["actions"]
             for c in a["citations"] if c["doc_id"] == "SOP-DISR-001"}
    assert cited == {"SOP-DISR-001:v2"}  # the stale v1 is never cited


def test_correction_that_does_not_fix_the_problem_does_not_enable_retry(world_factory):
    w = world_factory("DEMO-001")
    snap = w.start("DEMO-006")
    add_corrected_sop(w.pack_manifest, review_due="2027-04-01")  # still before the signal date 2027-04-05
    w.ingest()
    assert w.repos.knowledge.knowledge_fingerprint() != w.repos.decisions.list_review_cases(snap.run_id)[0] \
        .knowledge_fingerprint_at_open
    assert w.runner.allowed_review_actions(snap.run_id) == ["close", "escalate"]


def test_generation_reason_after_knowledge_change_offers_only_retrieval_retry(world_factory):
    w = world_factory("DEMO-004")
    snap = w.start("DEMO-004")
    assert snap.pending["allowed_actions"] == ["regenerate", "close", "escalate"]
    add_corrected_sop(w.pack_manifest)
    w.ingest()
    assert w.runner.allowed_review_actions(snap.run_id) == ["retry_retrieval", "close", "escalate"]


def test_review_resume_that_bypasses_the_runner_is_refused_by_the_node(world_factory):
    from langgraph.types import Command

    w = world_factory("DEMO-001")
    snap = w.start("DEMO-006")
    bad = {"action": "regenerate", "rationale": RATIONALE, "actor_id": MANAGER,
           "interrupt_id": snap.pending["interrupt_id"]}
    w.runner.graph.invoke(Command(resume=bad), w.runner.config(snap.run_id))
    after = w.runner.snapshot(snap.run_id)
    assert after.status == "failed" and after.values["error"]["code"] == "INVALID_RESUME"
    assert w.count("manager_decisions", snap.run_id) == 0 and w.llm.calls == []
