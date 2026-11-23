"""Graph routing with equivalent scenarios: two equivalent feasible plans never reach manager approval."""

from __future__ import annotations

import services.scenario_generator as scenario_generator
from tests.support.graph import proposals_payload

SPLIT = {"use_on_hand_units": 200, "actions": [
    {"supplier_id": "SUP-BRIGHTON", "item_id": "ITEM-VALVE-200", "quantity": 300, "logistics_option_id": "LOG-AIR-01"},
    {"supplier_id": "SUP-BRIGHTON", "item_id": "ITEM-VALVE-200", "quantity": 300, "logistics_option_id": "LOG-AIR-01"}]}
INFEASIBLE = {"use_on_hand_units": 200, "actions": [
    {"supplier_id": "SUP-BRIGHTON", "item_id": "ITEM-VALVE-200", "quantity": 500, "logistics_option_id": "LOG-AIR-01"},
    {"supplier_id": "SUP-CALDERA", "item_id": "ITEM-VALVE-200", "quantity": 100, "logistics_option_id": "LOG-ROAD-01"}]}


def test_demo_005_equivalent_plans_regenerate_then_go_to_manual_review(world_factory):
    w = world_factory(None)
    # the live failure mode: "BRIGHTON 600 by air" and "BRIGHTON 300 + 300 by air", plus one infeasible plan
    w.llm.default = proposals_payload(w.picker, "DEMO-005", names=["G2"], extra=[SPLIT, INFEASIBLE])
    snap = w.start("DEMO-005")
    assert snap.status == "manual_review" and snap.pending["reason_code"] == "insufficient_feasible_scenarios"
    assert len(w.llm.calls) == 2  # one automatic regeneration, no re-ask needed (two distinct plans remained)
    for attempt in (1, 2):
        rows = w.repos.scenarios.list_scenarios(snap.run_id, 1, attempt)
        assert len(rows) == 2  # the equivalent split plan was dropped before validation
        assert len(w.repos.scenarios.feasible_scenario_ids(snap.run_id, 1, attempt)) == 1
    assert w.count("comparisons", snap.run_id) == 0 and w.repos.decisions.get_selection(snap.run_id) is None


def test_only_equivalent_plans_end_in_model_output_review(world_factory):
    w = world_factory(None)
    w.llm.default = proposals_payload(w.picker, "DEMO-005", names=["G2"], extra=[SPLIT])
    snap = w.start("DEMO-005")
    assert snap.status == "manual_review" and snap.pending["reason_code"] == "model_output_invalid"
    assert len(w.llm.calls) == 2 and w.count("response_scenarios", snap.run_id) == 0


def test_routing_counts_distinct_plans_even_if_equivalents_bypass_the_generator(world_factory, monkeypatch):
    # Defence in depth: simulate equivalents reaching validation (generator dedupe disabled for this test only).
    monkeypatch.setattr(scenario_generator, "_distinct_plans", lambda wire: (list(range(len(wire.scenarios))), []))
    w = world_factory(None)
    w.llm.default = proposals_payload(w.picker, "DEMO-005", names=["G2"], extra=[SPLIT])
    snap = w.start("DEMO-005")
    feasible = w.repos.scenarios.feasible_scenario_ids(snap.run_id, 1, 1)
    assert len(feasible) == 2  # both equivalent plans are individually feasible (checks are unchanged)
    assert snap.status == "manual_review" and snap.pending["reason_code"] == "insufficient_feasible_scenarios"
    events = [e for e in w.repos.audit.list_node_events(snap.run_id) if e.node.value == "constraint_validation"]
    assert events[0].detail == {"feasible": 2, "distinct_feasible": 1, "scenarios": 2} and events[0].route == "regenerate"
    assert w.count("comparisons", snap.run_id) == 0


def test_demo_001_with_genuinely_different_plans_still_reaches_approval(world):
    snap = world.start("DEMO-001")
    assert snap.status == "awaiting_approval" and len(snap.pending["feasible_scenario_ids"]) == 2
