"""Supplier Context data flags: deterministic, blocking vs warning, entity/reason/routing recorded."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from graph.nodes.supplier_context import FLAG_RULES, assess_supplier_context
from models.domain import Supplier
from models.signal import DisruptionSignal
from tests.support.graph import RATIONALE, MANAGER, proposals_payload, signal_bytes
from tests.support.knowledge import load_master

RUN = "1b4e28ba-2fa1-41d2-883f-0016d3cca427"
MASTER = load_master()
CONTRACTS = {"CTR-AURORA-2026"}


def disruption(**changes):
    import json

    raw = json.loads(signal_bytes("DEMO-001", **changes))
    return DisruptionSignal.model_validate(raw).to_disruption(run_id=RUN, source_filename="x.json",
                                                              source_sha256="0" * 64,
                                                              received_at=datetime(2026, 12, 1, tzinfo=timezone.utc))


def assess(d=None, items=None, suppliers=None, options=None, contracts=CONTRACTS):
    items = {i.item_id: i for i in MASTER["inventory_items"]} if items is None else items
    suppliers = {s.supplier_id: s for s in MASTER["suppliers"]} if suppliers is None else suppliers
    options = {o.option_id: o for o in MASTER["logistics_options"]} if options is None else options
    return assess_supplier_context(d or disruption(), items, suppliers, options, contracts)


def codes(flags):
    return [(f["code"], f["severity"]) for f in flags]


def test_shipped_master_data_has_no_flags_and_context_applies_remaining_capacity():
    context, flags = assess()
    assert flags == []
    assert context["suppliers"]["SUP-AURORA"]["case_capacity"] == 0  # A14: signal remaining capacity
    assert context["suppliers"]["SUP-BRIGHTON"]["case_capacity"] == 600
    assert context["available_on_hand"] == 200


@pytest.mark.parametrize("kwargs, expected", [
    ({"items": {}}, ("AFFECTED_ITEM_NOT_FOUND", "blocking")),
    ({"suppliers": {s.supplier_id: s for s in MASTER["suppliers"] if s.supplier_id != "SUP-AURORA"}},
     ("AFFECTED_SUPPLIER_NOT_FOUND", "blocking")),
    ({"options": {}}, ("NO_LOGISTICS_OPTION", "blocking")),
    ({"suppliers": {s.supplier_id: s for s in MASTER["suppliers"] if s.supplier_id == "SUP-AURORA"}},
     ("NO_ALTERNATIVE_SUPPLIER", "warning")),
    ({"contracts": set()}, ("CONTRACT_REF_NOT_APPROVED_SOURCE", "warning")),
])
def test_each_flag_is_raised_with_its_severity(kwargs, expected):
    _, flags = assess(**kwargs)
    assert expected in codes(flags)


def test_remaining_capacity_above_recorded_capacity_is_blocking():
    _, flags = assess(disruption(affected_supplier_remaining_capacity=5000))
    flag = next(f for f in flags if f["code"] == "REMAINING_CAPACITY_EXCEEDS_MASTER_CAPACITY")
    assert flag["severity"] == "blocking" and flag["entity"] == "supplier" and flag["entity_id"] == "SUP-AURORA"
    assert flag["field"] == "affected_supplier_remaining_capacity" and flag["routing"] == "controlled_error"


def test_flags_record_entity_reason_and_routing():
    _, flags = assess(contracts=set())
    flag = next(f for f in flags if f["code"] == "CONTRACT_REF_NOT_APPROVED_SOURCE")
    assert flag == {"code": "CONTRACT_REF_NOT_APPROVED_SOURCE", "severity": "warning", "entity": "supplier",
                    "entity_id": "SUP-AURORA", "field": "contract_ref", "detail": flag["detail"],
                    "routing": "continue"}
    assert all(set(f) == {"code", "severity", "entity", "entity_id", "field", "detail", "routing"} for f in flags)
    assert set(FLAG_RULES) >= {f["code"] for f in flags}


def test_valid_states_are_never_flagged():
    zero_cap = {s.supplier_id: (s.model_copy(update={"capacity_units": 0}) if s.supplier_id == "SUP-CALDERA" else s)
                for s in MASTER["suppliers"]}
    low_stock = {i.item_id: i.model_copy(update={"stock_on_hand": 10}) for i in MASTER["inventory_items"]}
    _, flags = assess(disruption(affected_supplier_remaining_capacity=0), items=low_stock, suppliers=zero_cap)
    assert flags == []  # zero capacity, zero remaining capacity, stock below reorder, unapproved suppliers: valid


def test_assessment_is_deterministic():
    assert assess(contracts=set()) == assess(contracts=set())


# ---- in the graph -----------------------------------------------------------------------------
def test_blocking_flag_routes_to_controlled_error_before_retrieval(world):
    snap = world.start("DEMO-001", affected_supplier_remaining_capacity=5000)
    assert snap.status == "failed" and snap.pending is None
    assert snap.values["error"]["code"] == "BLOCKING_DATA_FLAG"
    assert snap.values["error"]["flags"][0]["code"] == "REMAINING_CAPACITY_EXCEEDS_MASTER_CAPACITY"
    errors = world.repos.audit.get_history(snap.run_id).errors
    assert [(e.node.value, e.error_code) for e in errors] == [("supplier_context", "BLOCKING_DATA_FLAG")]
    assert [h["node"] for h in snap.values["node_history"]] == ["signal_intake", "supplier_context", "controlled_error"]
    assert world.count("retrieved_evidence", snap.run_id) == 0 and world.llm.calls == []
    # the blocking flag's details are kept where reviewers look: shared state and the recorded node event
    (flag,) = snap.values["data_flags"]
    assert (flag["code"], flag["entity_id"], flag["field"], flag["detail"]) == (
        "REMAINING_CAPACITY_EXCEEDS_MASTER_CAPACITY", "SUP-AURORA", "affected_supplier_remaining_capacity",
        "signal 5000 > recorded 2000")
    event = next(e for e in world.repos.audit.list_node_events(snap.run_id) if e.node.value == "supplier_context")
    assert event.detail["data_flags"][0]["code"] == "REMAINING_CAPACITY_EXCEEDS_MASTER_CAPACITY"


def test_missing_logistics_data_is_blocking_in_the_graph(world, monkeypatch):
    monkeypatch.setattr(world.repos.reference, "list_logistics_options", lambda *a, **k: [])
    snap = world.start("DEMO-001")
    assert snap.status == "failed" and snap.values["error"]["flags"][0]["code"] == "NO_LOGISTICS_OPTION"


def test_warning_flag_is_recorded_and_the_run_continues_to_approval(world_factory):
    master = load_master()
    master["suppliers"] = master["suppliers"] + [Supplier(
        supplier_id="SUP-ZED", name="Zed Components (synthetic)", allowlist_status="not_approved", lead_time_days=3,
        capacity_units=100, unit_price_cents=3000, risk_rating=3, contract_ref="CTR-NOPE")]
    w = world_factory("DEMO-001", master=master)
    snap = w.start("DEMO-001")
    assert snap.status == "awaiting_approval"
    flags = snap.values["data_flags"]
    assert codes(flags) == [("CONTRACT_REF_NOT_APPROVED_SOURCE", "warning")] and flags[0]["entity_id"] == "SUP-ZED"
    event = next(e for e in w.repos.audit.list_node_events(snap.run_id) if e.node.value == "supplier_context")
    assert event.detail["data_flags"][0]["code"] == "CONTRACT_REF_NOT_APPROVED_SOURCE"
    sid = snap.pending["feasible_scenario_ids"][0]
    done = w.runner.decide(snap.run_id, actor_id=MANAGER, decision="approve", scenario_id=sid, rationale=RATIONALE)
    assert done.status == "completed" and done.values["final_report"]["data_flags"] == flags
