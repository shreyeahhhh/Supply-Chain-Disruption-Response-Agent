"""Edge table (plan §7.4), routing invariants and the manual-review action policy (plan §10)."""

from __future__ import annotations

from langgraph.graph import END

from graph.review_policy import currently_allowed, envelope
from graph.routing import EDGES, router
from models.enums import EVIDENCE_REVIEW_REASONS, ManualReviewReason, NodeName

N = NodeName


def incoming(target):
    return sorted((src.value, route) for src, table in EDGES.items() for route, dst in table.items() if dst == target)


def test_edge_table_matches_the_plan():
    expected = {
        (N.SIGNAL_INTAKE, "ok"): N.SUPPLIER_CONTEXT, (N.SUPPLIER_CONTEXT, "ok"): N.POLICY_RETRIEVAL,
        (N.POLICY_RETRIEVAL, "ok"): N.SCENARIO_GENERATION, (N.POLICY_RETRIEVAL, "manual_review"): N.MANUAL_REVIEW,
        (N.SCENARIO_GENERATION, "ok"): N.CONSTRAINT_VALIDATION,
        (N.SCENARIO_GENERATION, "manual_review"): N.MANUAL_REVIEW,
        (N.CONSTRAINT_VALIDATION, "ok"): N.RISK_COMPARISON,
        (N.CONSTRAINT_VALIDATION, "regenerate"): N.SCENARIO_GENERATION,
        (N.CONSTRAINT_VALIDATION, "manual_review"): N.MANUAL_REVIEW,
        (N.RISK_COMPARISON, "ok"): N.MANAGER_APPROVAL, (N.MANAGER_APPROVAL, "approve"): N.REPORTING,
        (N.MANAGER_APPROVAL, "regenerate"): N.SCENARIO_GENERATION, (N.MANAGER_APPROVAL, "manual_review"): N.MANUAL_REVIEW,
        (N.REPORTING, "ok"): END, (N.MANUAL_REVIEW, "retry_retrieval"): N.POLICY_RETRIEVAL,
        (N.MANUAL_REVIEW, "regenerate"): N.SCENARIO_GENERATION, (N.MANUAL_REVIEW, "close"): END,
        (N.MANUAL_REVIEW, "escalate"): END,
    }
    actual = {(src, route): dst for src, table in EDGES.items() for route, dst in table.items()
              if route != "controlled_error"}
    assert actual == expected
    assert all(table["controlled_error"] == N.CONTROLLED_ERROR for table in EDGES.values())


def test_reporting_only_after_approval_and_approval_only_after_comparison():
    assert incoming(N.REPORTING) == [("manager_approval", "approve")]
    assert incoming(N.MANAGER_APPROVAL) == [("risk_comparison", "ok")]
    assert incoming(N.RISK_COMPARISON) == [("constraint_validation", "ok")]


def test_unknown_route_fails_closed():
    assert router(N.CONSTRAINT_VALIDATION)({"route": "approve"}) == "controlled_error"
    assert router(N.MANAGER_APPROVAL)({"route": None}) == "controlled_error"


# ---- manual-review policy ------------------------------------------------------------------------
def allowed(reason, **kw):
    base = dict(retries_used=0, max_retries=2, fingerprint_now="A", fingerprint_at_open="A",
                fingerprint_at_retrieval="A", last_round_evidenced=True, evidence_precheck=lambda: True)
    base.update(kw)
    return currently_allowed(ManualReviewReason(reason), **base)


def test_regenerate_is_never_offered_for_evidence_reasons():
    for reason in EVIDENCE_REVIEW_REASONS:
        assert "regenerate" not in envelope(reason, retries_used=0, max_retries=2)
        assert "regenerate" not in allowed(reason.value, fingerprint_now="B")


def test_evidence_retry_requires_a_correction_and_a_passing_precheck():
    assert allowed("stale_source") == ["close", "escalate"]  # nothing changed
    assert allowed("stale_source", fingerprint_now="B", evidence_precheck=lambda: False) == ["close", "escalate"]
    assert allowed("stale_source", fingerprint_now="B") == ["retry_retrieval", "close", "escalate"]


def test_generation_reasons_offer_regenerate_only_with_unchanged_evidence():
    assert allowed("insufficient_feasible_scenarios") == ["regenerate", "close", "escalate"]
    assert allowed("manager_rejected", fingerprint_now="B") == ["retry_retrieval", "close", "escalate"]


def test_context_budget_and_retry_limit_leave_only_close_and_escalate():
    assert allowed("context_budget_exceeded") == ["close", "escalate"]
    assert allowed("insufficient_feasible_scenarios", retries_used=2) == ["close", "escalate"]
    assert envelope(ManualReviewReason.PROVIDER_ERROR, retries_used=2, max_retries=2) == ["close", "escalate"]


def test_current_actions_never_exceed_the_stored_envelope():
    for reason in ManualReviewReason:
        for fp in ("A", "B"):
            env = set(envelope(reason, retries_used=1, max_retries=2))
            assert set(allowed(reason.value, retries_used=1, fingerprint_now=fp)) <= env
