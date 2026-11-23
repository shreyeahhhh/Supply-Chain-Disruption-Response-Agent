"""Generator distinctness: equivalent plans are dropped; fewer than two distinct plans -> re-ask -> manual review."""

from __future__ import annotations

import pytest

from services.errors import ModelOutputError
from services.llm_service import GroqStructuredClient
from services.scenario_generator import ScenarioGenerator
from services.scenario_identity import proposal_identity
from tests.llm.conftest import G1, FakeGroq, Payloads, ok, outcome_for, scenario
from tests.validation.conftest import context

AIR600 = scenario("AIR600", [("SUP-BRIGHTON", 600, "LOG-AIR-01")])
AIR300x2 = scenario("AIR300x2", [("SUP-BRIGHTON", 300, "LOG-AIR-01"), ("SUP-BRIGHTON", 300, "LOG-AIR-01")])
ROAD600 = scenario("ROAD600", [("SUP-BRIGHTON", 600, "LOG-ROAD-01")])
CALDERA = scenario("CALDERA", [("SUP-CALDERA", 500, "LOG-AIR-01")])
G1_REVERSED = {**G1, "proposal_key": "G1rev", "actions": list(reversed(G1["actions"]))}


def make(settings, clock, script):
    fake = FakeGroq(script)
    llm = GroqStructuredClient(settings, client=fake, sleep=clock.sleep, clock=clock)
    return ScenarioGenerator(llm, settings, clock=clock), fake


def gen(g):
    return g.generate(context(), outcome_for(), budget_seq=1, attempt_in_budget=1)


@pytest.mark.parametrize("pair", [[AIR600, AIR300x2], [G1, G1_REVERSED]], ids=["split-quantity", "reordered-actions"])
def test_equivalent_pair_does_not_meet_the_minimum_and_is_re_asked(settings, clock, pair):
    g, fake = make(settings, clock, [ok({"scenarios": pair}), ok(Payloads.valid)])
    result = gen(g)
    assert result.reasks == 1 and len(fake.calls) == 2
    assert any("distinct plans" in e for e in result.validation_errors)
    assert "distinct plans" in fake.calls[1]["messages"][-1]["content"]


def test_repeated_equivalent_output_ends_in_model_output_invalid(settings, clock):
    g, fake = make(settings, clock, [ok({"scenarios": [AIR600, AIR300x2]}), ok({"scenarios": [AIR300x2, AIR600]})])
    with pytest.raises(ModelOutputError) as exc:
        gen(g)
    assert exc.value.manual_review_reason == "model_output_invalid" and len(fake.calls) == 2


def test_equivalent_repeat_is_dropped_when_two_distinct_plans_remain(settings, clock):
    g, fake = make(settings, clock, [ok({"scenarios": [AIR600, AIR300x2, ROAD600]})])
    result = gen(g)
    assert result.reasks == 0 and len(fake.calls) == 1
    assert len(result.proposals) == 2
    assert [p.title for p in result.proposals] == ["Scenario AIR600", "Scenario ROAD600"]  # first of each plan kept
    assert {a.logistics_option_id for p in result.proposals for a in p.actions} == {"LOG-AIR-01", "LOG-ROAD-01"}
    assert any("AIR300x2" in n and "AIR600" in n for n in result.validation_errors)


@pytest.mark.parametrize("pair", [[AIR600, ROAD600], [AIR600, CALDERA]], ids=["different-option", "different-supplier"])
def test_genuine_differences_are_kept_without_a_re_ask(settings, clock, pair):
    g, fake = make(settings, clock, [ok({"scenarios": pair})])
    result = gen(g)
    assert result.reasks == 0 and len(result.proposals) == 2 and len(fake.calls) == 1
    assert len({proposal_identity(p) for p in result.proposals}) == 2
