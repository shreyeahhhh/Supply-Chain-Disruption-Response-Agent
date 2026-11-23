"""Canonical plan identity and distinct-feasible routing (deterministic; no LLM involved)."""

from __future__ import annotations

import pytest

from services.scenario_calculator import ActionInput, ProposalInput
from services.scenario_identity import canonical_plan, first_occurrences, proposal_identity
from services.validation_service import NextStep, ValidationService, next_step
from tests.validation.conftest import ALT, AIR, INV, RUN, STD, context, manifest_evidence

I = "ITEM-VALVE-200"


def p(*actions, u=200, title="", refs=None):
    acts = tuple(ActionInput(s, I, q, o, refs or (ALT, AIR if o == "LOG-AIR-01" else STD)) for s, q, o in actions)
    return ProposalInput(use_on_hand_units=u, actions=acts, on_hand_evidence_refs=(INV,) if u else (), title=title)


def test_split_quantity_is_the_same_plan_as_the_aggregated_quantity():
    assert proposal_identity(p(("SUP-BRIGHTON", 600, "LOG-AIR-01"))) == \
           proposal_identity(p(("SUP-BRIGHTON", 300, "LOG-AIR-01"), ("SUP-BRIGHTON", 300, "LOG-AIR-01")))
    assert proposal_identity(p(("SUP-BRIGHTON", 600, "LOG-AIR-01"))) == \
           proposal_identity(p(("SUP-BRIGHTON", 100, "LOG-AIR-01"), ("SUP-BRIGHTON", 200, "LOG-AIR-01"),
                               ("SUP-BRIGHTON", 300, "LOG-AIR-01")))


def test_action_order_does_not_matter():
    a = p(("SUP-BRIGHTON", 600, "LOG-ROAD-01"), ("SUP-CALDERA", 200, "LOG-ROAD-01"))
    b = p(("SUP-CALDERA", 200, "LOG-ROAD-01"), ("SUP-BRIGHTON", 600, "LOG-ROAD-01"))
    assert proposal_identity(a) == proposal_identity(b)


def test_titles_narrative_and_citations_do_not_matter():
    a = p(("SUP-BRIGHTON", 600, "LOG-AIR-01"), title="Fast option")
    b = p(("SUP-BRIGHTON", 600, "LOG-AIR-01"), title="Something else", refs=(ALT, AIR, STD))
    assert proposal_identity(a) == proposal_identity(b)


@pytest.mark.parametrize("other", [
    p(("SUP-CALDERA", 600, "LOG-AIR-01")),                                              # different supplier
    p(("SUP-BRIGHTON", 600, "LOG-ROAD-01")),                                            # different logistics option
    p(("SUP-BRIGHTON", 300, "LOG-AIR-01"), ("SUP-BRIGHTON", 300, "LOG-ROAD-01")),       # split across options
    p(("SUP-BRIGHTON", 500, "LOG-AIR-01")),                                             # different quantity
    p(("SUP-BRIGHTON", 600, "LOG-AIR-01"), u=100),                                      # different on-hand use
])
def test_genuine_differences_are_different_plans(other):
    assert proposal_identity(p(("SUP-BRIGHTON", 600, "LOG-AIR-01"))) != proposal_identity(other)


def test_first_occurrences_keeps_order_and_maps_duplicates():
    keys = [canonical_plan(0, [("S", I, 1, "O")]), canonical_plan(0, [("T", I, 1, "O")]),
            canonical_plan(0, [("S", I, 1, "O")])]
    assert first_occurrences(keys) == ([0, 1], {2: 0})


def test_equivalent_feasible_scenarios_count_once_for_routing():
    ctx = context("DEMO-005")  # only one approved feasible plan exists: 200 on hand + BRIGHTON 600 by air
    service = ValidationService(repos=None)  # persistence not used (persist=False)
    av = service.validate_attempt(
        run_id=RUN, budget_seq=1, attempt_in_budget=1, persist=False, now=None, ctx=ctx,
        evidence=manifest_evidence(ctx.disruption.signal_date),
        proposals=[p(("SUP-BRIGHTON", 600, "LOG-AIR-01")),
                   p(("SUP-BRIGHTON", 300, "LOG-AIR-01"), ("SUP-BRIGHTON", 300, "LOG-AIR-01"))])
    assert len(av.feasible_ids) == 2  # each is genuinely feasible on its own (checks unchanged)
    assert len(av.distinct_feasible_ids) == 1 and not av.meets_minimum
    assert next_step(len(av.distinct_feasible_ids), 1, 2) == NextStep.REGENERATE
    assert next_step(len(av.distinct_feasible_ids), 2, 2) == NextStep.MANUAL_REVIEW
    dup = [f for f in av.feedback() if "equivalent_to" in f]
    assert dup and dup[0]["equivalent_to"] == av.distinct_feasible_ids[0]


def test_two_genuinely_different_feasible_plans_still_proceed():
    ctx = context("DEMO-001")
    av = ValidationService(repos=None).validate_attempt(
        run_id=RUN, budget_seq=1, attempt_in_budget=1, persist=False, now=None, ctx=ctx,
        evidence=manifest_evidence(ctx.disruption.signal_date),
        proposals=[p(("SUP-BRIGHTON", 600, "LOG-ROAD-01"), ("SUP-CALDERA", 200, "LOG-ROAD-01")),
                   p(("SUP-BRIGHTON", 600, "LOG-AIR-01"), ("SUP-CALDERA", 200, "LOG-AIR-01"))])
    assert len(av.distinct_feasible_ids) == 2 and av.meets_minimum
    assert next_step(len(av.distinct_feasible_ids), 1, 2) == NextStep.RISK_COMPARISON
