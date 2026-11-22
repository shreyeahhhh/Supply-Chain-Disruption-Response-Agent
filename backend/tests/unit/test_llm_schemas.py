from __future__ import annotations

import copy

import pytest

from models.llm_schemas import (
    FORBIDDEN_DECISION_FIELDS,
    ProposalContext,
    ProposalValidationError,
    build_wire_schema,
    strict_compliance_problems,
    validate_proposals,
)

CTX = ProposalContext(
    supplier_ids=("S2", "S3", "S4"),
    item_id="ITEM-A",
    logistics_option_ids=("L1", "L2", "L3"),
    usable_chunk_ids=("SUP-CONTRACT:v2:alt:c0", "SOP-DISRUPTION:v1:std:c0", "SOP-DISRUPTION:v1:air:c0"),
    on_hand_allowed=True,
)


def scenario(key="G1", **kw):
    base = {
        "proposal_key": key,
        "title": "Split S2/S3 by road",
        "use_on_hand_units": 200,
        "on_hand_evidence_refs": [],
        "actions": [{"supplier_id": "S2", "item_id": "ITEM-A", "quantity": 600, "logistics_option_id": "L3",
                     "evidence_refs": ["SUP-CONTRACT:v2:alt:c0", "SOP-DISRUPTION:v1:std:c0"]}],
        "assumptions": [{"text": "Road capacity is available.", "evidence_refs": []}],
        "trade_offs": [],
        "risk_narrative": "Moderate.",
    }
    base.update(kw)
    return base


def payload(*scenarios):
    return {"scenarios": list(scenarios) or [scenario("G1"), scenario("G2")]}


# ---- wire schema ------------------------------------------------------------------------
def test_wire_schema_is_strict_mode_compliant():
    assert strict_compliance_problems(build_wire_schema(CTX)) == []


def test_wire_schema_has_no_decision_fields_and_uses_run_enums():
    schema = build_wire_schema(CTX)
    text = str(schema)
    for name in FORBIDDEN_DECISION_FIELDS:
        assert f"'{name}'" not in text
    action = schema["$defs"]["action"]["properties"]
    assert action["supplier_id"]["enum"] == ["S2", "S3", "S4"]
    assert action["item_id"]["enum"] == ["ITEM-A"]
    assert schema["$defs"]["chunk_refs"]["items"]["enum"] == sorted(CTX.usable_chunk_ids)


def test_wire_schema_fixes_on_hand_to_zero_when_unavailable():
    ctx = ProposalContext(**{**CTX.__dict__, "on_hand_allowed": False})
    assert build_wire_schema(ctx)["$defs"]["scenario"]["properties"]["use_on_hand_units"]["enum"] == [0]


def test_checker_detects_violations():
    schema = build_wire_schema(CTX)
    broken = copy.deepcopy(schema)
    broken["$defs"]["action"]["additionalProperties"] = True
    broken["$defs"]["action"]["required"].remove("quantity")
    broken["$defs"]["action"]["properties"]["quantity"]["minimum"] = 1
    broken["$defs"]["scenario"]["properties"]["total_cost"] = {"type": "integer"}
    problems = strict_compliance_problems(broken)
    assert any("additionalProperties" in p for p in problems)
    assert any("every property must be required" in p for p in problems)
    assert any("'minimum' not allowed" in p for p in problems)
    assert any("total_cost" in p for p in problems)


def test_context_requires_usable_evidence():
    with pytest.raises(ValueError):
        ProposalContext(supplier_ids=("S2",), item_id="I", logistics_option_ids=("L1",), usable_chunk_ids=(),
                        on_hand_allowed=True)


# ---- Python-side validation -----------------------------------------------------------------
def test_valid_two_scenarios_accepted():
    assert len(validate_proposals(payload(), CTX).scenarios) == 2


@pytest.mark.parametrize(
    ("raw", "fragment"),
    [
        (payload(scenario("G1")), "at least 2"),
        (payload(*[scenario(f"G{i}") for i in range(5)]), "at most 4"),
        (payload(scenario("G1"), scenario("G1")), "unique"),
        (payload(scenario("G1", extra="x"), scenario("G2")), "Extra inputs"),
        (payload(scenario("G1", actions=[{**scenario()["actions"][0], "quantity": 0}]), scenario("G2")), "greater than 0"),
        (payload(scenario("G1", actions=[{**scenario()["actions"][0], "quantity": "600"}]), scenario("G2")), "integer"),
        (payload(scenario("G1", actions=[{**scenario()["actions"][0], "supplier_id": "S9"}]), scenario("G2")), "unknown supplier"),
        (payload(scenario("G1", actions=[{**scenario()["actions"][0], "item_id": "ITEM-B"}]), scenario("G2")), "must be"),
        (payload(scenario("G1", actions=[{**scenario()["actions"][0], "logistics_option_id": "L9"}]), scenario("G2")), "unknown option"),
        (payload(scenario("G1", actions=[{**scenario()["actions"][0], "evidence_refs": ["FOREIGN:v1:x:c0"]}]), scenario("G2")),
         "not a usable chunk"),
        (payload(scenario("G1", assumptions=[{"text": "t", "evidence_refs": ["nope"]}]), scenario("G2")), "not a usable chunk"),
        (payload(scenario("G1", actions=[], use_on_hand_units=0), scenario("G2")), "at least one action"),
        (payload(scenario("G1", total_cost_cents=1), scenario("G2")), "Extra inputs"),
    ],
)
def test_invalid_proposals_rejected(raw, fragment):
    with pytest.raises(ProposalValidationError) as exc:
        validate_proposals(raw, CTX)
    assert fragment in str(exc.value)


def test_on_hand_use_rejected_when_not_available():
    ctx = ProposalContext(**{**CTX.__dict__, "on_hand_allowed": False})
    with pytest.raises(ProposalValidationError, match="on-hand use not available"):
        validate_proposals(payload(), ctx)
