"""Evidence validation: per-action tags, contractual scope, mode scope, severity condition,
validity status, loose-citation negatives N1-N6 (plan §9.4)."""

from __future__ import annotations

from datetime import date

import pytest

from models.enums import DocType, MEMBERSHIP_ONLY
from services.evidence_validator import EvidenceIndex, EvidenceRef, validate_evidence
from services.scenario_calculator import ActionInput, ClaimInput, ProposalInput
from tests.validation.conftest import AIR, ALLOW, ALT, INV, SPEND, STD, context, manifest_evidence, proposal

B, C, D, E = "SUP-BRIGHTON", "SUP-CALDERA", "SUP-DUNMORE", "SUP-EASTLAKE"


def failures(validation):
    return {(c.claim_ref, str(getattr(c.required_tag, "value", c.required_tag))): c.failure_reason
            for c in validation.checks if not c.passed}


def test_correct_citations_are_supported(evidence_2026):
    p = proposal(("SUP-BRIGHTON", 600, "LOG-ROAD-01"), ("SUP-CALDERA", 200, "LOG-ROAD-01"), refs=[ALT, STD])
    v = validate_evidence("s", p, context(), evidence_2026)
    assert v.evidence_supported and failures(v) == {}
    assert v.required_tags_by_action[0][0].value == "alternate_supplier_sourcing"


# ---- severity condition (T6 brief point 3) ------------------------------------------------------
@pytest.mark.parametrize("severity", ["low", "medium"])
def test_air_freight_rejected_for_low_and_medium_severity(evidence_2026, severity):
    ctx = context(severity=severity)
    p = proposal((B, 600, "LOG-AIR-01"), (C, 200, "LOG-AIR-01"), refs=[ALT, AIR])
    v = validate_evidence("s", p, ctx, evidence_2026)
    assert not v.evidence_supported
    assert f"{AIR}:SEVERITY_NOT_PERMITTED:{severity}" in failures(v)[("action:0", "expedited_air_freight")]
    assert f"{AIR}:SEVERITY_NOT_PERMITTED:{severity}" in failures(v)[("action:1", "expedited_air_freight")]
    assert set(failures(v)) == {("action:0", "expedited_air_freight"), ("action:1", "expedited_air_freight")}


@pytest.mark.parametrize("severity", ["low", "medium"])
def test_road_freight_unaffected_by_severity(evidence_2026, severity):
    p = proposal((B, 600, "LOG-ROAD-01"), (C, 200, "LOG-ROAD-01"), refs=[ALT, STD])
    assert validate_evidence("s", p, context(severity=severity), evidence_2026).evidence_supported


@pytest.mark.parametrize("severity", ["high", "critical"])
def test_air_freight_permitted_for_high_and_critical(evidence_2026, severity):
    p = proposal((B, 600, "LOG-AIR-01"), (C, 200, "LOG-AIR-01"), refs=[ALT, AIR])
    assert validate_evidence("s", p, context(severity=severity), evidence_2026).evidence_supported


def test_retrieved_air_chunk_alone_never_authorises_air_for_low_severity(evidence_2026):
    """Even citing every chunk in the pack cannot authorise air freight for a low-severity case."""
    every_chunk = list(evidence_2026.usable_ids)
    p = proposal((B, 600, "LOG-AIR-01"), u=200, refs=every_chunk)
    v = validate_evidence("s", p, context(severity="low"), evidence_2026)
    assert not v.evidence_supported
    assert "SEVERITY_NOT_PERMITTED:low" in failures(v)[("action:0", "expedited_air_freight")]


# ---- supplier-specific contractual restriction (T6 brief point 4) -------------------------------
@pytest.mark.parametrize("supplier", [D, E])
def test_supplier_outside_contract_scope_is_unsupported(evidence_2026, supplier):
    p = proposal((supplier, 600, "LOG-ROAD-01"), refs=[ALT, STD])
    v = validate_evidence("s", p, context(), evidence_2026)
    assert set(failures(v)) == {("action:0", "alternate_supplier_sourcing")}
    assert f"{ALT}:SUPPLIER_OUT_OF_SCOPE" in failures(v)[("action:0", "alternate_supplier_sourcing")]


def test_affected_supplier_needs_no_alternate_sourcing_evidence(evidence_2026):
    p = proposal(("SUP-AURORA", 400, "LOG-ROAD-01"), refs=[STD])
    v = validate_evidence("s", p, context(), evidence_2026)
    assert v.required_tags_by_action[0] == (v.required_tags_by_action[0][0],)
    assert v.required_tags_by_action[0][0].value == "standard_freight" and v.evidence_supported


# ---- validity of cited evidence (T5 controls preserved) --------------------------------------------
def test_stale_evidence_cannot_support_any_claim():
    stale = manifest_evidence(date(2027, 4, 5))  # SOP review overdue
    p = proposal((B, 600, "LOG-ROAD-01"), refs=[ALT, STD])
    v = validate_evidence("s", p, context("DEMO-006"), stale)
    assert f"{STD}:CHUNK_NOT_USABLE:stale_review_expired" in failures(v)[("action:0", "standard_freight")]
    assert failures(v)[("on_hand", "use_on_hand_inventory")] == f"{INV}:CHUNK_NOT_USABLE:stale_review_expired"
    assert not v.evidence_supported


@pytest.mark.parametrize("status", ["expired", "not_yet_effective", "superseded", "below_threshold", "unapproved"])
def test_every_non_usable_status_is_rejected(status):
    ref = EvidenceRef(chunk_id="X", doc_id="CTR", version=1, doc_type=DocType.CONTRACT, status=status,
                      tags=({"tag": "alternate_supplier_sourcing", "scope_supplier_ids": None, "scope_modes": None},))
    p = proposal((B, 600, "LOG-ROAD-01"), u=0, refs=["X"])
    v = validate_evidence("s", p, context(), EvidenceIndex([ref]))
    assert failures(v)[("action:0", "alternate_supplier_sourcing")] == f"X:CHUNK_NOT_USABLE:{status}"


def test_foreign_chunk_not_in_run_evidence(evidence_2026):
    p = proposal((B, 600, "LOG-ROAD-01"), u=0, refs=["OTHER-RUN:chunk"])
    v = validate_evidence("s", p, context(), evidence_2026)
    assert failures(v)[("action:0", "alternate_supplier_sourcing")] == "OTHER-RUN:chunk:CHUNK_NOT_IN_RUN_EVIDENCE"


# ---- loose citations N1-N6 -------------------------------------------------------------------------
def test_n1_air_action_with_only_sourcing_and_road_citations(evidence_2026):
    p = proposal((B, 600, "LOG-AIR-01"), (C, 200, "LOG-ROAD-01"), refs=[ALT, STD])
    assert failures(validate_evidence("s", p, context(), evidence_2026))[("action:0", "expedited_air_freight")]


def test_n2_mode_outside_freight_scope():
    road_only = EvidenceRef(chunk_id="R", doc_id="SOP", version=1, doc_type=DocType.SOP, status="usable",
                            tags=({"tag": "standard_freight", "scope_supplier_ids": None, "scope_modes": ["road"]},))
    sourcing = EvidenceRef(chunk_id="A", doc_id="CTR", version=1, doc_type=DocType.CONTRACT, status="usable",
                           tags=({"tag": "alternate_supplier_sourcing", "scope_supplier_ids": None, "scope_modes": None},))
    p = proposal((B, 600, "LOG-SEA-01"), u=0, refs=["A", "R"])
    v = validate_evidence("s", p, context(), EvidenceIndex([road_only, sourcing]))
    assert set(failures(v)) == {("action:0", "standard_freight")}
    assert "R:MODE_OUT_OF_SCOPE" in failures(v)[("action:0", "standard_freight")]


def test_n3_supplier_outside_sourcing_scope():
    only_b = EvidenceRef(chunk_id="A", doc_id="CTR", version=1, doc_type=DocType.CONTRACT, status="usable",
                         tags=({"tag": "alternate_supplier_sourcing", "scope_supplier_ids": [B], "scope_modes": None},))
    p = proposal((C, 200, "LOG-ROAD-01"), u=0, refs=["A", STD])
    v = validate_evidence("s", p, context(), EvidenceIndex([only_b, *manifest_evidence(date(2026, 12, 1))._refs.values()]))
    assert failures(v)[("action:0", "alternate_supplier_sourcing")].startswith("A:SUPPLIER_OUT_OF_SCOPE")


def test_n4_background_policy_chunks_never_support_actions(evidence_2026):
    p = proposal((B, 600, "LOG-ROAD-01"), u=0, refs=[ALLOW, SPEND])
    v = validate_evidence("s", p, context(), evidence_2026)
    assert set(failures(v)) == {("action:0", "alternate_supplier_sourcing"), ("action:0", "standard_freight")}


def test_n5_citations_are_per_action(evidence_2026):
    p = ProposalInput(use_on_hand_units=0, actions=(
        ActionInput(B, "ITEM-VALVE-200", 600, "LOG-ROAD-01", (ALT, STD)),
        ActionInput(C, "ITEM-VALVE-200", 200, "LOG-ROAD-01", ())))
    v = validate_evidence("s", p, context(), evidence_2026)
    assert failures(v) == {("action:1", "alternate_supplier_sourcing"): "NO_CITED_EVIDENCE",
                           ("action:1", "standard_freight"): "NO_CITED_EVIDENCE"}


def test_n6_on_hand_needs_the_inventory_tag(evidence_2026):
    p = proposal((B, 600, "LOG-ROAD-01"), refs=[ALT, STD], on_hand_refs=[STD])
    assert failures(validate_evidence("s", p, context(), evidence_2026)) == {
        ("on_hand", "use_on_hand_inventory"): f"{STD}:TAG_MISSING"}


# ---- narrative claims --------------------------------------------------------------------------------
def test_narrative_refs_must_be_valid_and_unreferenced_claims_create_no_check(evidence_2026):
    p = ProposalInput(use_on_hand_units=0, actions=(ActionInput(B, "ITEM-VALVE-200", 600, "LOG-ROAD-01", (ALT, STD)),),
                      assumptions=(ClaimInput("Road capacity is available.", ()),
                                   ClaimInput("Policy allows it.", ("BOGUS",))))
    v = validate_evidence("s", p, context(), evidence_2026)
    assert [(c.claim_ref, c.required_tag) for c in v.checks if c.required_tag == MEMBERSHIP_ONLY] == \
        [("assumption:1", MEMBERSHIP_ONLY)]
    assert not v.evidence_supported


def test_scenario_without_material_claims_is_not_supported():
    v = validate_evidence("s", ProposalInput(use_on_hand_units=0, actions=()), context(), EvidenceIndex([]))
    assert v.evidence_supported is False


def test_from_retrieval_adapter_keeps_usable_status_over_duplicates():
    from types import SimpleNamespace

    def hit(status):
        return SimpleNamespace(chunk_id="C", doc_id="D", version=1, doc_type=DocType.SOP, status=status,
                               tags=[], conditions={})

    outcome = SimpleNamespace(results=[SimpleNamespace(hits=[hit("below_threshold")]),
                                       SimpleNamespace(hits=[hit("usable")])])
    assert EvidenceIndex.from_retrieval(outcome).get("C").status == "usable"
