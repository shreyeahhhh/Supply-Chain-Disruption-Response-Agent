"""Reproduce the documented outcomes of the official MVP cases with the real implementation,
plus deterministic comparison and the fewer-than-two-feasible rule."""

from __future__ import annotations

import pytest

from models.enums import ScenarioValidationStatus
from services.comparison_service import RankInput, compare
from services.validation_service import NextStep, next_step, validate_scenario
from tests.validation.conftest import EXPECTED, NOW, case_entry, cited, context, manifest_evidence

OFFICIAL = EXPECTED["dataset_scope"]["official_mvp_cases"]
GOLDEN = [(c, g) for c in OFFICIAL for g in case_entry(c)["golden_scenarios"]]


def run_golden(case_id, name):
    ctx = context(case_id)
    entry = case_entry(case_id)["golden_scenarios"][name]
    from datetime import date

    evidence = manifest_evidence(ctx.disruption.signal_date)
    return entry, validate_scenario(f"{case_id}/{name}", cited(entry["proposal"], ctx), ctx, evidence)


def test_official_cases_are_exactly_demo_001_to_005():
    assert OFFICIAL == ["DEMO-001", "DEMO-002", "DEMO-003", "DEMO-004", "DEMO-005"]


@pytest.mark.parametrize(("case_id", "name"), GOLDEN, ids=[f"{c}-{g}" for c, g in GOLDEN])
def test_golden_scenario_reproduced_by_implementation(case_id, name):
    entry, v = run_golden(case_id, name)
    exp = entry["expected"]
    f = v.figures
    assert f.requested_supply_units == exp["requested_supply_units"]
    assert f.quantity_by_supplier == exp["quantity_by_supplier"]
    assert [a.delivery_date.isoformat() for a in f.actions] == exp["delivery_dates"]
    assert sorted(f"{s}/{o}" for s, o in f.shipment_legs) == exp["shipment_legs"]
    assert (f.purchase_cost_cents, f.logistics_cost_cents, f.total_cost_cents) == \
        (exp["purchase_cost_cents"], exp["logistics_cost_cents"], exp["total_cost_cents"])
    for check in v.checks:
        documented = exp["checks"][check.check.value]
        assert check.passed == documented["passed"], check.check
        assert list(check.violations) == documented["violations"], check.check
    for i, action_evidence in enumerate(exp["action_evidence"]):
        action_checks = [c for c in v.evidence.checks if c.claim_ref == f"action:{i}"]
        assert all(c.passed for c in action_checks) == action_evidence["supported_by_approved_pack"]
    assert v.evidence.evidence_supported == exp["evidence_supported"]
    assert v.feasible == exp["feasible"]


@pytest.mark.parametrize("case_id", OFFICIAL)
def test_feasible_set_per_case_matches_documentation(case_id):
    feasible = [name for name in case_entry(case_id)["golden_scenarios"] if run_golden(case_id, name)[1].feasible]
    assert feasible == case_entry(case_id)["expected_feasible_golden"]


def test_isolated_failure_per_constraint_is_reproduced():
    isolated = {}
    for case_id, name in GOLDEN:
        _, v = run_golden(case_id, name)
        failing = [c.check.value for c in v.checks if not c.passed]
        if len(failing) == 1:
            isolated.setdefault(failing[0], []).append(f"{case_id}/{name}")
    assert set(isolated) == {"stock", "lead_time", "spend_limit", "supplier_allowlist"}


@pytest.mark.parametrize(("case_id", "expected_step"), [
    ("DEMO-001", NextStep.RISK_COMPARISON), ("DEMO-002", NextStep.REGENERATE), ("DEMO-003", NextStep.REGENERATE),
    ("DEMO-004", NextStep.REGENERATE), ("DEMO-005", NextStep.REGENERATE)])
def test_golden_sets_route_per_brd_rule(case_id, expected_step):
    feasible = sum(run_golden(case_id, n)[1].feasible for n in case_entry(case_id)["golden_scenarios"])
    assert next_step(feasible, attempt_in_budget=1, max_attempts=2) == expected_step
    if expected_step == NextStep.REGENERATE:
        assert next_step(feasible, attempt_in_budget=2, max_attempts=2) == NextStep.MANUAL_REVIEW


@pytest.mark.parametrize(("feasible", "attempt", "max_attempts", "step"), [
    (2, 1, 2, NextStep.RISK_COMPARISON), (5, 2, 2, NextStep.RISK_COMPARISON), (1, 1, 2, NextStep.REGENERATE),
    (0, 1, 2, NextStep.REGENERATE), (1, 2, 2, NextStep.MANUAL_REVIEW), (0, 1, 1, NextStep.MANUAL_REVIEW),
    (1, 2, 3, NextStep.REGENERATE)])
def test_next_step_rule(feasible, attempt, max_attempts, step):
    assert next_step(feasible, attempt, max_attempts) == step


def test_severity_variant_of_demo_001_loses_the_air_scenario():
    ctx = context("DEMO-001", severity="medium")
    evidence = manifest_evidence(ctx.disruption.signal_date)
    entries = case_entry("DEMO-001")["golden_scenarios"]
    results = {n: validate_scenario(n, cited(e["proposal"], ctx), ctx, evidence) for n, e in entries.items()}
    assert results["G1"].feasible and not results["G2"].feasible and not results["G3"].feasible
    assert all(c.passed for c in results["G2"].checks)  # the four checks pass; evidence severity rule fails it
    assert next_step(sum(r.feasible for r in results.values()), 1, 2) == NextStep.REGENERATE


# ---- comparison -----------------------------------------------------------------------------------------
def demo001_rank_inputs():
    return [run_golden("DEMO-001", n)[1].rank_input() for n in ("G1", "G2")]


def test_comparison_ranks_feasible_scenarios_deterministically():
    comp = compare("1b4e28ba-2fa1-41d2-883f-0016d3cca427", 1, 1, demo001_rank_inputs(), created_at=NOW)
    ranking = {r["scenario_id"]: r for r in comp.ranking}
    assert ranking["DEMO-001/G2"]["rank"] == 1 and ranking["DEMO-001/G2"]["score"] == 0.4
    assert ranking["DEMO-001/G1"]["rank"] == 2 and ranking["DEMO-001/G1"]["score"] == 0.6
    assert all("selected" not in r for r in comp.ranking)
    first = comp.rationale[0]
    assert "fastest delivery" in first["text"] and "lowest risk" in first["text"] and first["evidence"]


def test_comparison_refuses_infeasible_or_too_few():
    inputs = demo001_rank_inputs()
    _, infeasible = run_golden("DEMO-001", "G3")
    with pytest.raises(ValueError, match="only feasible"):
        compare("r", 1, 1, [*inputs, infeasible.rank_input()], created_at=NOW)
    with pytest.raises(ValueError, match="at least two"):
        compare("r", 1, 1, inputs[:1], created_at=NOW)
    with pytest.raises(ValueError, match="weights"):
        compare("r", 1, 1, inputs, created_at=NOW, weights={"cost": 1.0})


def test_ties_broken_by_scenario_id():
    base = demo001_rank_inputs()[0]
    twins = [RankInput(**{**base.__dict__, "scenario_id": sid}) for sid in ("b", "a")]
    comp = compare("1b4e28ba-2fa1-41d2-883f-0016d3cca427", 1, 1, twins, created_at=NOW)
    assert [r["scenario_id"] for r in comp.ranking] == ["a", "b"]
    assert all(t.validation_status == ScenarioValidationStatus.FEASIBLE for t in twins)
