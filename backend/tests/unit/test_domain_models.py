from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from pydantic import ValidationError

from models.api_models import ManagerDecisionRequest, ManualReviewRequest
from models.domain import (
    Comparison,
    ConstraintResult,
    EvidenceCheck,
    GenerationAttempt,
    InventoryItem,
    ManagerDecision,
    ManualReviewCase,
    PolicySource,
    ResponseScenario,
    RetrievedEvidence,
    ScenarioAction,
    SectionTag,
    Supplier,
    WorkflowRun,
    derive_validation_status,
)
from models.enums import (
    ApprovalDecision,
    CheckName,
    DecisionKind,
    DocType,
    EvidenceTag,
    ManualReviewAction,
    ScenarioValidationStatus,
    TransportMode,
)
from models.ids import approval_interrupt_seq, chunk_id, interrupt_id, new_run_id, scenario_id

NOW = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)
RUN = "1b4e28ba-2fa1-41d2-883f-0016d3cca427"


def result(check, passed=True):
    return ConstraintResult(scenario_id="s", check_name=check, passed=passed, observed="o", threshold="t",
                            violation=None if passed else "V", evaluated_at=NOW)


# ---- ids -----------------------------------------------------------------------------
def test_stable_ids_are_deterministic():
    assert scenario_id(RUN, 1, 2, 0) == f"{RUN}:b1:a2:s0" == scenario_id(RUN, 1, 2, 0)
    assert chunk_id("SOP-DISRUPTION", 1, "air", 3) == "SOP-DISRUPTION:v1:air:c3"
    assert interrupt_id(RUN, "approval", 3) == f"{RUN}:approval:3"
    assert approval_interrupt_seq(2, 1, 2) == 3 and approval_interrupt_seq(1, 2, 2) == 2
    assert new_run_id() != new_run_id()


@pytest.mark.parametrize("bad", [lambda: scenario_id("not-a-uuid", 1, 1, 0), lambda: scenario_id(RUN, 0, 1, 0),
                                 lambda: chunk_id("bad id", 1, "s", 0), lambda: interrupt_id(RUN, "other", 1)])
def test_invalid_id_inputs_rejected(bad):
    with pytest.raises(ValueError):
        bad()


# ---- feasibility derivation (BRD 5.1) ---------------------------------------------------
def test_feasible_only_when_all_checks_pass_and_evidence_supported():
    passing = [result(c) for c in CheckName]
    assert derive_validation_status(passing, True) == ScenarioValidationStatus.FEASIBLE
    assert derive_validation_status(passing, False) == ScenarioValidationStatus.INFEASIBLE
    for failing in CheckName:
        mixed = [result(c, passed=c != failing) for c in CheckName]
        assert derive_validation_status(mixed, True) == ScenarioValidationStatus.INFEASIBLE


def test_derivation_requires_all_four_checks():
    with pytest.raises(ValueError):
        derive_validation_status([result(CheckName.STOCK)], True)


def test_failed_check_requires_violation():
    with pytest.raises(ValidationError):
        ConstraintResult(scenario_id="s", check_name=CheckName.STOCK, passed=False, observed="o", threshold="t",
                         evaluated_at=NOW)


# ---- scenario model ---------------------------------------------------------------------
def scenario(**kw):
    base = dict(scenario_id=scenario_id(RUN, 1, 1, 0), run_id=RUN, budget_seq=1, attempt_in_budget=1, idx=0,
                title="S", use_on_hand_units=200,
                actions=(ScenarioAction(action_idx=0, supplier_id="S2", item_id="ITEM-A", quantity=600,
                                        logistics_option_id="L3"),), created_at=NOW)
    base.update(kw)
    return ResponseScenario(**base)


def test_scenario_id_must_be_derived():
    with pytest.raises(ValidationError):
        scenario(scenario_id="random")


def test_scenario_has_no_selected_field():
    assert "selected" not in ResponseScenario.model_fields


def test_feasible_scenario_must_be_evidence_supported():
    with pytest.raises(ValidationError):
        scenario(validation_status=ScenarioValidationStatus.FEASIBLE, evidence_supported=False, validated_at=NOW)
    with pytest.raises(ValidationError):
        scenario(validation_status=ScenarioValidationStatus.PENDING, evidence_supported=True)


def test_scenario_needs_an_action_or_on_hand_use():
    with pytest.raises(ValidationError):
        scenario(actions=(), use_on_hand_units=0)


def test_comparison_never_selects_and_needs_two():
    with pytest.raises(ValidationError):
        Comparison(run_id=RUN, budget_seq=1, attempt_in_budget=1, ranking=({"scenario_id": "a", "rank": 1},),
                   rationale=(), weights={}, created_at=NOW)
    with pytest.raises(ValidationError):
        Comparison(run_id=RUN, budget_seq=1, attempt_in_budget=1,
                   ranking=({"scenario_id": "a", "rank": 1, "selected": True}, {"scenario_id": "b", "rank": 2}),
                   rationale=(), weights={}, created_at=NOW)


# ---- decisions ----------------------------------------------------------------------------
def decision(**kw):
    base = dict(run_id=RUN, decision_seq=1, kind=DecisionKind.APPROVAL, decision=ApprovalDecision.APPROVE,
                scenario_id="x", budget_seq=1, attempt_in_budget=1, rationale="Cheapest feasible plan.",
                actor_id="mgr1", interrupt_id="i", decided_at=NOW)
    base.update(kw)
    return ManagerDecision(**base)


def test_valid_approval_decision_keeps_identity_rationale_and_time():
    d = decision()
    assert (d.actor_id, d.rationale, d.decided_at) == ("mgr1", "Cheapest feasible plan.", NOW)


@pytest.mark.parametrize(
    "change",
    [
        {"scenario_id": None},  # approve without scenario
        {"rationale": "short"},
        {"decided_at": datetime(2026, 12, 1, 9)},  # naive timestamp
        {"decision": ManualReviewAction.CLOSE},  # wrong vocabulary for kind
        {"grants_new_budget": True},
        {"review_seq": 1},
    ],
)
def test_invalid_approval_decisions(change):
    with pytest.raises(ValidationError):
        decision(**change)


def test_manual_review_decision_rules():
    ok = decision(kind=DecisionKind.MANUAL_REVIEW, decision=ManualReviewAction.REGENERATE, scenario_id=None,
                  budget_seq=None, attempt_in_budget=None, review_seq=1, grants_new_budget=True)
    assert ok.grants_new_budget
    with pytest.raises(ValidationError):  # close never grants a budget
        decision(kind=DecisionKind.MANUAL_REVIEW, decision=ManualReviewAction.CLOSE, scenario_id=None,
                 budget_seq=None, attempt_in_budget=None, review_seq=1, grants_new_budget=True)
    with pytest.raises(ValidationError):  # approval vocabulary in manual review
        decision(kind=DecisionKind.MANUAL_REVIEW, decision=ApprovalDecision.APPROVE, scenario_id=None,
                 budget_seq=None, attempt_in_budget=None, review_seq=1)


def test_review_case_always_allows_close_and_escalate():
    with pytest.raises(ValidationError):
        ManualReviewCase(run_id=RUN, review_seq=1, reason_code="stale_source",
                         allowed_actions=(ManualReviewAction.CLOSE,), knowledge_fingerprint_at_open="a" * 64,
                         opened_at=NOW)


def test_api_decision_request_has_no_free_text_action():
    with pytest.raises(ValidationError):
        ManagerDecisionRequest.model_validate({"decision": "approve", "scenario_id": "x",
                                               "rationale": "Good enough plan.", "action": "Air freight"})
    with pytest.raises(ValidationError):
        ManagerDecisionRequest.model_validate({"decision": "approve", "rationale": "Good enough plan."})
    with pytest.raises(ValidationError):
        ManagerDecisionRequest.model_validate({"decision": "maybe", "rationale": "Good enough plan."})
    assert ManualReviewRequest.model_validate({"action": "escalate", "rationale": "Needs legal input."})


# ---- reference data and knowledge ---------------------------------------------------------
def test_zero_capacity_supplier_is_valid():
    assert Supplier(supplier_id="S1", name="x", allowlist_status="approved", lead_time_days=6, capacity_units=0,
                    unit_price_cents=3500, risk_rating=3).capacity_units == 0


def test_supplier_requires_price():
    with pytest.raises(ValidationError):
        Supplier(supplier_id="S1", name="x", allowlist_status="approved", lead_time_days=6, capacity_units=1,
                 unit_price_cents=None, risk_rating=3)


@pytest.mark.parametrize(("stock", "reorder", "expected"), [(250, 50, 200), (40, 50, 0), (50, 50, 0)])
def test_available_on_hand(stock, reorder, expected):
    assert InventoryItem(item_id="I", description="d", stock_on_hand=stock, reorder_level=reorder,
                         demand_units=1).available_on_hand == expected


def test_approved_policy_source_needs_approver():
    with pytest.raises(ValidationError):
        PolicySource(doc_id="D", version=1, name="n", doc_type=DocType.SOP, approval_status="approved",
                     effective_date=date(2026, 1, 1), review_due_date=date(2027, 1, 1), file_name="f",
                     sha256="a" * 64, registered_at=NOW)


@pytest.mark.parametrize(
    "kw",
    [
        dict(doc_type=DocType.SUPPLIER_POLICY, tag=EvidenceTag.EXPEDITED_AIR_FREIGHT, scope_modes=(TransportMode.AIR,)),
        dict(doc_type=DocType.SOP, tag=EvidenceTag.EXPEDITED_AIR_FREIGHT, scope_modes=(TransportMode.SEA,)),
        dict(doc_type=DocType.SOP, tag=EvidenceTag.STANDARD_FREIGHT, scope_modes=(TransportMode.AIR,)),
        dict(doc_type=DocType.SOP, tag=EvidenceTag.STANDARD_FREIGHT),
        dict(doc_type=DocType.SUPPLIER_POLICY, tag=EvidenceTag.SPEND_APPROVAL_POLICY, scope_supplier_ids=("S2",)),
        dict(doc_type=DocType.CONTRACT, tag=EvidenceTag.ALTERNATE_SUPPLIER_SOURCING, scope_supplier_ids=()),
    ],
)
def test_invalid_section_tags(kw):
    with pytest.raises(ValidationError):
        SectionTag(doc_id="D", version=1, section_id="s", **kw)


def test_retrieved_evidence_must_be_approved_and_top_three():
    base = dict(run_id=RUN, retrieval_round=1, query_id="Q", query_text="q", doc_type=DocType.SOP, tag=None,
                rank=1, chunk_id="c", score=0.5, doc_id="D", doc_name="d", version=1, approval_status="approved",
                page=1, section_id="s", evidence_status="usable", created_at=NOW)
    RetrievedEvidence(**base)
    with pytest.raises(ValidationError):
        RetrievedEvidence(**{**base, "approval_status": "draft"})
    with pytest.raises(ValidationError):
        RetrievedEvidence(**{**base, "rank": 4})


def test_workflow_run_rejects_secrets_and_other_providers():
    base = dict(run_id=RUN, submitted_by="biz1", max_scenario_attempts=2, max_manual_review_retries=2,
                llm_model="openai/gpt-oss-120b", embedding_model="m", config={"top_k": 3}, created_at=NOW,
                updated_at=NOW)
    WorkflowRun(**base)
    with pytest.raises(ValidationError):
        WorkflowRun(**{**base, "config": {"groq_api_key": "secret"}})
    with pytest.raises(ValidationError):
        WorkflowRun(**{**base, "llm_provider": "openai"})
    with pytest.raises(ValidationError):
        WorkflowRun(**{**base, "attempt_in_budget": 3})


def test_generation_attempt_trigger_and_header_rules():
    with pytest.raises(ValidationError):  # human-triggered without decision
        GenerationAttempt(run_id=RUN, budget_seq=1, attempt_in_budget=2, trigger="manager_request_changes",
                          started_at=NOW)
    with pytest.raises(ValidationError):  # auth header stored
        GenerationAttempt(run_id=RUN, budget_seq=1, attempt_in_budget=1, trigger="initial", started_at=NOW,
                          rate_limit_headers={"Authorization": "Bearer x"})


def test_evidence_check_rules():
    with pytest.raises(ValidationError):
        EvidenceCheck(scenario_id="s", claim_ref="action:0", required_tag="made_up_tag", passed=True,
                      supporting_chunk_ids=("c",))
    with pytest.raises(ValidationError):
        EvidenceCheck(scenario_id="s", claim_ref="action:0", required_tag=EvidenceTag.STANDARD_FREIGHT, passed=True)
    with pytest.raises(ValidationError):
        EvidenceCheck(scenario_id="s", claim_ref="whatever", passed=True)
