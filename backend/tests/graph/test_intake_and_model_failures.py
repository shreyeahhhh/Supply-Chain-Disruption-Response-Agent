"""Signal Intake validation -> controlled_error, and LLM failures -> manual review (no fabricated scenarios)."""

from __future__ import annotations

import pytest

from graph.errors import RequestRejected
from services.errors import ContextBudgetExceeded, ModelProviderError
from tests.support.graph import ADMIN, MANAGER, RATIONALE, ScriptedLLM, proposals_payload, signal_bytes


@pytest.mark.parametrize("kwargs, code", [
    ({"filename": "signal.txt"}, "INVALID_FILE_TYPE"),
    ({"content_type": "text/plain"}, "INVALID_CONTENT_TYPE"),
    ({"content": b"{" + b" " * 70_000 + b"}"}, "FILE_TOO_LARGE"),
    ({"content": b"\xff\xfe\x00{"}, "INVALID_ENCODING"),
    ({"content": b'{"schema_version": "1.0",'}, "MALFORMED_JSON"),
    ({"content": b"[1, 2, 3]"}, "SCHEMA_INVALID"),
    ({"content": signal_bytes("DEMO-001", priority="urgent")}, "SCHEMA_INVALID"),
    ({"content": signal_bytes("DEMO-001", required_by_date="2026-11-01")}, "SCHEMA_INVALID"),
    ({"content": signal_bytes("DEMO-001", affected_supplier_id="SUP-NOBODY")}, "UNKNOWN_REFERENCE"),
    ({"content": signal_bytes("DEMO-001", affected_item_id="ITEM-NONE")}, "UNKNOWN_REFERENCE"),
])
def test_invalid_input_ends_in_controlled_error_with_a_run_error(world, kwargs, code):
    snap = world.start("DEMO-001", **kwargs)
    assert snap.status == "failed" and snap.values["error"]["code"] == code
    history = world.repos.audit.get_history(snap.run_id)
    assert [(e.node.value, e.error_code) for e in history.errors] == [("signal_intake", code)]
    assert history.disruption is None and world.llm.calls == []
    assert "Traceback" not in history.errors[0].message


@pytest.mark.parametrize("actor, status", [(ADMIN, 403), ("U-NOBODY", 401), ("U-MGR-02", 401)])
def test_only_active_business_users_or_managers_can_submit(world, actor, status):
    with pytest.raises(RequestRejected) as exc:
        world.start("DEMO-001", actor=actor)
    assert exc.value.status == status and world.count("workflow_runs") == 0


@pytest.mark.parametrize("error, reason, outcome", [
    (ModelProviderError("upstream unavailable"), "provider_error", "provider_error"),
    (ModelProviderError("timed out", kind="timeout"), "provider_error", "provider_error"),
    (ModelProviderError("429 beyond budget", kind="rate_limited",
                        diagnostics={"rate_limit_429_count": 1, "rate_limit_headers": {"retry-after": "60"}}),
     "rate_limited", "rate_limited"),
    (ContextBudgetExceeded("prompt too large; nothing sent"), "context_budget_exceeded", "context_budget_exceeded"),
])
def test_model_failures_route_to_manual_review_without_scenarios(world_factory, error, reason, outcome):
    w = world_factory(None, script=[error])
    snap = w.start("DEMO-001")
    assert snap.status == "manual_review" and snap.pending["reason_code"] == reason
    attempts = w.repos.generation.list_attempts(snap.run_id)
    assert [(a.attempt_in_budget, a.outcome.value) for a in attempts] == [(1, outcome)]
    assert w.count("response_scenarios", snap.run_id) == 0 and snap.values["scenarios"] == []
    assert len(w.llm.calls) == 1  # no immediate retry, no fallback model
    expected = ["close", "escalate"] if reason == "context_budget_exceeded" else ["regenerate", "close", "escalate"]
    assert snap.pending["allowed_actions"] == expected


def test_invalid_model_output_is_re_asked_once_then_goes_to_manual_review(world_factory):
    one_scenario = {"scenarios": []}
    w = world_factory(None, script=[one_scenario, one_scenario])
    snap = w.start("DEMO-001")
    assert snap.pending["reason_code"] == "model_output_invalid" and len(w.llm.calls) == 2
    assert w.repos.generation.list_attempts(snap.run_id)[0].outcome.value == "model_output_invalid"
    assert w.count("response_scenarios", snap.run_id) == 0


def test_invalid_output_followed_by_valid_output_proceeds(world_factory):
    w = world_factory(None, script=[{"scenarios": []}])
    w.llm.default = proposals_payload(w.picker, "DEMO-001")
    snap = w.start("DEMO-001")
    assert snap.status == "awaiting_approval" and len(w.llm.calls) == 2


def test_regenerate_after_provider_error_reaches_approval(world_factory):
    w = world_factory(None, script=[ModelProviderError("upstream unavailable")])
    w.llm.default = proposals_payload(w.picker, "DEMO-001")
    snap = w.start("DEMO-001")
    after = w.runner.review(snap.run_id, actor_id=MANAGER, action="regenerate", rationale=RATIONALE)
    assert after.status == "awaiting_approval"
    attempts = w.repos.generation.list_attempts(after.run_id)
    assert [(a.budget_seq, a.attempt_in_budget, a.trigger.value) for a in attempts] == [
        (1, 1, "initial"), (2, 1, "manual_review_regenerate")]
    assert attempts[1].trigger_decision_seq == 1


def test_no_eligible_supplier_goes_to_manual_review_without_a_model_call(world_factory, monkeypatch):
    w = world_factory("DEMO-001")
    real = w.runner.nodes.d.generator.allowed_options
    monkeypatch.setattr(w.runner.nodes.d.generator, "allowed_options",
                        lambda ctx, ev: {**real(ctx, ev), "supplier_ids": []})
    snap = w.start("DEMO-001")
    assert snap.pending["reason_code"] == "insufficient_feasible_scenarios" and w.llm.calls == []
    assert w.count("generation_attempts", snap.run_id) == 0
