"""All five official MVP cases (DEMO-001..005) through the real graph, plus the two negative fixtures.

The scripted model proposes the documented golden scenarios (only IDs the strict schema offers), so
routes and feasibility are decided entirely by T5 retrieval and T6 validation.
"""

from __future__ import annotations

import pytest

from models.enums import BRD_NODES
from tests.support.graph import EXPECTED, MANAGER, RATIONALE, case_entry

OFFICIAL = EXPECTED["dataset_scope"]["official_mvp_cases"]


def history(snap):
    return [(h["node"], h["route"]) for h in snap.values["node_history"]]


def test_demo_001_pauses_for_approval_then_reports(world):
    snap = world.start("DEMO-001")
    # Review gate: paused at manager approval, no selection, no report.
    assert snap.status == "awaiting_approval" and snap.pending["kind"] == "manager_approval"
    assert world.runner.graph.get_state(world.runner.config(snap.run_id)).next == ("manager_approval",)
    assert world.repos.decisions.get_selection(snap.run_id) is None and world.count("reports", snap.run_id) == 0
    assert len(snap.pending["feasible_scenario_ids"]) == 2
    ranking = snap.pending["comparison"]["ranking"]
    assert all("selected" not in r for r in ranking)
    # G2 (air: fastest, lowest risk) ranks first, as documented in plan §8.6.
    first = next(s for s in snap.values["scenarios"] if s["scenario_id"] == ranking[0]["scenario_id"])
    assert {a["logistics_option_id"] for a in first["proposal"]["actions"]} == {"LOG-AIR-01"}

    chosen = ranking[1]["scenario_id"]  # the manager may approve any feasible scenario, not only rank 1
    done = world.runner.decide(snap.run_id, actor_id=MANAGER, decision="approve", scenario_id=chosen,
                               rationale=RATIONALE)
    assert done.status == "completed" and done.pending is None
    events = [e.node for e in world.repos.audit.list_node_events(snap.run_id)]
    assert events == list(BRD_NODES)  # all eight BRD nodes, in order, once each
    report = world.repos.reports.get_report(snap.run_id)
    assert report.selected_scenario_id == chosen == done.values["selected_scenario_id"]
    body = report.report
    assert body["decision"]["approver_id"] == MANAGER and body["decision"]["rationale"] == RATIONALE
    assert len(body["checks"]) == 4 and all(c["passed"] for c in body["checks"])
    for action in body["selected_scenario"]["actions"]:
        assert action["citations"] and all({"doc_id", "version", "page", "section_id", "chunk_id", "score"} <= set(c)
                                           for c in action["citations"])
    assert body["model_config"]["llm_model"] == "openai/gpt-oss-120b"


@pytest.mark.parametrize("case_id", [c for c in OFFICIAL if c != "DEMO-001"])
def test_infeasible_official_cases_regenerate_once_then_go_to_manual_review(world_factory, case_id):
    w = world_factory(case_id, sub=case_id)
    entry = case_entry(case_id)
    snap = w.start(case_id)
    assert entry["expected_route"] == "auto_regenerate_then_manual_review"
    assert snap.status == "manual_review" and snap.pending["kind"] == "manual_review"
    assert snap.pending["reason_code"] == entry["expected_manual_review_reason"] == "insufficient_feasible_scenarios"
    assert len(w.llm.calls) == 2  # one automatic regeneration inside the budget (MAX_SCENARIO_ATTEMPTS=2)
    attempts = w.repos.generation.list_attempts(snap.run_id)
    assert [(a.attempt_in_budget, a.trigger.value, a.outcome.value) for a in attempts] == [
        (1, "initial", "scenarios_generated"), (2, "auto_retry_insufficient_feasible", "scenarios_generated")]
    assert attempts[1].feedback and attempts[1].feedback[0]["source"] == "auto_retry_insufficient_feasible"
    second_prompt = w.llm.calls[1]["messages"][-1]["content"]
    assert "previous_attempt_feedback" in second_prompt
    feasible = [w.repos.scenarios.feasible_scenario_ids(snap.run_id, 1, a) for a in (1, 2)]
    expected_feasible = len(entry["expected_feasible_golden"])
    assert all(len(f) == expected_feasible < 2 for f in feasible)
    assert w.count("comparisons", snap.run_id) == 0 and w.repos.decisions.get_selection(snap.run_id) is None
    assert snap.pending["allowed_actions"] == ["regenerate", "close", "escalate"]
    assert history(snap)[-1] == ("constraint_validation", "manual_review")


def test_demo_006_stale_evidence_goes_to_manual_review_without_any_model_call(world_factory):
    w = world_factory("DEMO-001", sub="d6")
    snap = w.start("DEMO-006")
    assert snap.status == "manual_review" and snap.pending["reason_code"] == "stale_source"
    assert w.llm.calls == [] and w.count("generation_attempts", snap.run_id) == 0
    assert snap.pending["allowed_actions"] == ["close", "escalate"]  # no correction yet; regenerate never offered
    assert "regenerate" not in snap.pending["envelope"]


def test_demo_007_invalid_signal_ends_in_controlled_error(world):
    snap = world.start("DEMO-007", filename="DEMO-007.json")
    assert snap.status == "failed" and snap.pending is None
    assert snap.values["error"]["code"] == "SCHEMA_INVALID"
    assert world.count("disruptions", snap.run_id) == 0 and world.llm.calls == []
    assert [e.error_code for e in world.repos.audit.get_history(snap.run_id).errors] == ["SCHEMA_INVALID"]
