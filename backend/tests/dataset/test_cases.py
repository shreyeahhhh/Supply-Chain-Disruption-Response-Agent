from __future__ import annotations

import json
from datetime import date

import pytest
from pydantic import ValidationError

from models.enums import CheckName
from models.signal import DisruptionSignal
from services.knowledge_manifest import DocumentStatus, classify_document

MANDATORY_ROUTES = {"proceed_to_manager_approval", "auto_regenerate_then_manual_review",
                    "manual_review_before_generation", "controlled_error"}


def _signal(paths, name) -> dict:
    return json.loads((paths["cases"] / name).read_text(encoding="utf-8"))


def _cases(expected) -> dict:
    return {c["case_id"]: c for c in expected["cases"]}


def test_every_signal_file_has_exactly_one_documented_outcome(paths, expected):
    files = sorted(p.name for p in paths["cases"].glob("DEMO-*.json"))
    documented = sorted(c["signal_file"] for c in expected["cases"])
    assert files == documented and len(files) >= 6
    for case in expected["cases"]:
        assert case["expected_route"] in MANDATORY_ROUTES
        assert case["route_rationale"] and case["summary"]
        assert "evidence" in case and "golden_scenarios" in case


def test_valid_signals_validate_and_invalid_signal_is_rejected(paths, expected):
    for case in expected["cases"]:
        raw = _signal(paths, case["signal_file"])
        assert raw["case_id"] == case["case_id"]
        if case["expected_route"] == "controlled_error":
            with pytest.raises(ValidationError):
                DisruptionSignal.model_validate(raw)
            # Each defect is rejected on its own (field errors are reported before model-level rules).
            without_extra = {k: v for k, v in raw.items() if k != "priority"}
            with pytest.raises(ValidationError, match="required_by_date"):
                DisruptionSignal.model_validate(without_extra)
            with pytest.raises(ValidationError, match="priority"):
                DisruptionSignal.model_validate({**raw, "required_by_date": raw["signal_date"]})
        else:
            DisruptionSignal.model_validate(raw)


def test_ids_in_cases_and_golden_proposals_exist_in_master_data(paths, expected, master):
    suppliers = {s.supplier_id for s in master["suppliers"]}
    items = {i.item_id for i in master["inventory_items"]}
    options = {o.option_id for o in master["logistics_options"]}
    for case in expected["cases"]:
        raw = _signal(paths, case["signal_file"])
        assert raw["affected_supplier_id"] in suppliers and raw["affected_item_id"] in items
        for golden in case["golden_scenarios"].values():
            for action in golden["proposal"]["actions"]:
                assert action["supplier_id"] in suppliers
                assert action["item_id"] in items
                assert action["logistics_option_id"] in options


def test_exactly_five_official_mvp_cases(expected):
    """BRD §3/§5: 3-5 synthetic cases. DEMO-006/007 are negative-test fixtures only."""
    scope = expected["dataset_scope"]
    assert scope["official_mvp_cases"] == ["DEMO-001", "DEMO-002", "DEMO-003", "DEMO-004", "DEMO-005"]
    assert scope["negative_test_fixtures"] == ["DEMO-006", "DEMO-007"]
    roles = {c["case_id"]: c["dataset_role"] for c in expected["cases"]}
    assert [k for k, v in roles.items() if v == "official_mvp_case"] == scope["official_mvp_cases"]
    assert [k for k, v in roles.items() if v == "negative_test_fixture"] == scope["negative_test_fixtures"]


def test_all_mandatory_routes_are_covered(expected):
    assert {c["expected_route"] for c in expected["cases"]} == MANDATORY_ROUTES


def test_each_constraint_has_an_isolating_golden_scenario(expected):
    isolated: dict[str, list[str]] = {c.value: [] for c in CheckName}
    for case in expected["cases"]:
        for name, golden in case["golden_scenarios"].items():
            failing = [k for k, v in golden["expected"]["checks"].items() if not v["passed"]]
            if len(failing) == 1:
                isolated[failing[0]].append(f"{case['case_id']}/{name}")
                assert golden["isolates"] == failing[0]
            elif not failing:
                assert golden["isolates"] == "none"
    assert all(isolated.values()), isolated


def test_failed_checks_always_name_their_violation(expected):
    for case in expected["cases"]:
        for golden in case["golden_scenarios"].values():
            for check, outcome in golden["expected"]["checks"].items():
                assert outcome["passed"] == (outcome["violations"] == []), check


def test_positive_and_negative_conditions_present(expected):
    cases = _cases(expected)
    assert len(cases["DEMO-001"]["expected_feasible_golden"]) >= 2  # normal: at least two feasible
    for case_id in ("DEMO-002", "DEMO-003", "DEMO-004"):
        assert cases[case_id]["expected_feasible_golden"] == []
    assert len(cases["DEMO-005"]["expected_feasible_golden"]) == 1  # fewer than two feasible
    assert cases["DEMO-006"]["evidence"]["overall"] == "stale_source"
    assert cases["DEMO-006"]["evidence"]["llm_called"] is False
    assert cases["DEMO-006"]["expected_allowed_actions_until_corrected"] == ["close", "escalate"]
    assert cases["DEMO-007"]["expected_failed_node"] == "signal_intake"


def test_documented_figures_are_internally_consistent(expected):
    """Arithmetic identities of the documented data (not a business calculation)."""
    for case in expected["cases"]:
        for name, golden in case["golden_scenarios"].items():
            e, p = golden["expected"], golden["proposal"]
            assert e["total_cost_cents"] == e["purchase_cost_cents"] + e["logistics_cost_cents"], name
            assert e["requested_supply_units"] == p["use_on_hand_units"] + sum(a["quantity"] for a in p["actions"])
            assert sum(e["quantity_by_supplier"].values()) == sum(a["quantity"] for a in p["actions"])
            assert len(e["delivery_dates"]) == len(p["actions"])
            assert e["all_checks_pass"] == all(c["passed"] for c in e["checks"].values())
            assert e["feasible"] == (e["all_checks_pass"] and e["evidence_supported"])
            assert p["use_on_hand_units"] <= expected["conventions"]["available_on_hand_units"]


def test_feasible_goldens_listed_match_scenarios(expected):
    for case in expected["cases"]:
        listed = sorted(case["expected_feasible_golden"])
        actual = sorted(n for n, g in case["golden_scenarios"].items() if g["expected"]["feasible"])
        assert listed == actual, case["case_id"]


def test_evidence_expectations_agree_with_document_metadata(paths, expected, pack_manifest):
    """Stale only where the manifest dates say so; all other cases fall inside every review window."""
    for case in expected["cases"]:
        if case["expected_route"] == "controlled_error":
            continue
        on = date.fromisoformat(_signal(paths, case["signal_file"])["signal_date"])
        statuses = {d.doc_id: classify_document(d, pack_manifest.documents, on) for d in pack_manifest.documents}
        stale = {k for k, v in statuses.items() if v == DocumentStatus.STALE_REVIEW_EXPIRED}
        if case["evidence"]["overall"] == "stale_source":
            assert stale == {"SOP-DISR-001"}
        else:
            assert stale == set(), case["case_id"]


def test_actions_outside_contract_scope_are_documented_as_unsupported(expected, pack_manifest):
    scope = set(pack_manifest.documents[0].sections[2].tags[0].scope_supplier_ids)
    for case in expected["cases"]:
        for golden in case["golden_scenarios"].values():
            for action, evidence in zip(golden["proposal"]["actions"], golden["expected"]["action_evidence"]):
                assert evidence["supported_by_approved_pack"] == (action["supplier_id"] in scope)
