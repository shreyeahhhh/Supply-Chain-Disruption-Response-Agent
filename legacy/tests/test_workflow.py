"""End-to-end LangGraph workflow tests (real graph, mocked models and LLM)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

pytest.importorskip("langgraph")

import services.workflow_service as agent  # noqa: E402

if not agent._LANGGRAPH_AVAILABLE:
    pytest.skip("LangGraph/LangChain dependencies not available", allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402
from langgraph.types import Command  # noqa: E402


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------
class FakeLLM:
    """Returns canned structured output per schema and records every prompt."""

    def __init__(self, severity: str = "CRITICAL", fail: bool = False, options=None):
        self.severity = severity
        self.fail = fail
        self.options = options
        self.prompts: list[str] = []

    def with_structured_output(self, schema):
        llm = self

        class _Runner:
            def invoke(self, prompt):
                llm.prompts.append(prompt)
                if llm.fail:
                    raise RuntimeError("LLM unavailable")
                if schema is agent.RiskAssessmentSchema:
                    return schema(
                        severity=llm.severity,
                        reasoning="Canned assessment.",
                        key_risk_factor="weather",
                    )
                if llm.options is not None:
                    return schema(options=llm.options)
                return schema(
                    options=[
                        {
                            "action": "Expedited Air Freight",
                            "description": "Fly it.",
                            "estimated_delay_reduction_days": 7.0,
                            "confidence": 0.9,
                            "rationale": "Fastest.",
                        },
                        {
                            "action": "Re-routing",
                            "description": "Divert.",
                            "estimated_delay_reduction_days": 3.0,
                            "confidence": 0.7,
                            "rationale": "Cheaper.",
                        },
                        {
                            "action": "Standard Shipping",
                            "description": "Wait.",
                            "estimated_delay_reduction_days": 0.0,
                            "confidence": 0.3,
                            "rationale": "No change.",
                        },
                    ]
                )

        return _Runner()


def _install_fakes(monkeypatch, llm: FakeLLM):
    classifier = MagicMock()
    classifier.predict_proba.return_value = [[0.9, 0.1]]
    cost_model = MagicMock()
    cost_model.predict.return_value = [12000.0]

    monkeypatch.setattr(agent.model_service, "load_disruption_classifier", lambda: classifier)
    monkeypatch.setattr(agent.model_service, "load_cost_predictor", lambda: cost_model)
    monkeypatch.setattr(
        agent.retrieval_service,
        "retrieve_context",
        lambda query, k=3: "no history",
    )
    monkeypatch.setattr(agent.llm_service, "get_llm", lambda: llm)
    return classifier, cost_model


@pytest.fixture()
def llm(monkeypatch):
    fake = FakeLLM()
    _install_fakes(monkeypatch, fake)
    return fake


@pytest.fixture()
def graph():
    return agent.compile_graph()


def _delayed_order(**overrides):
    order = {
        "Order_ID": "T-1",
        "Delay_Days": 6,
        "Delivery_Status": "Delayed",
        "Shipping_Cost_USD": 10000.0,
        "Product_Category": "Electronics",
        "Route_Type": "International",
        "Transportation_Mode": "Sea",
        "Origin_City": "Shanghai",
        "Destination_City": "Rotterdam",
    }
    order.update(overrides)
    return order


def _normal_order():
    return _delayed_order(Order_ID="T-0", Delay_Days=0, Delivery_Status="On Time")


def _start(graph, order, thread_id):
    config = {"configurable": {"thread_id": thread_id}}
    graph.invoke(
        {"order": order, "order_id": thread_id, "audit_log": [], "reasoning_trace": []},
        config=config,
    )
    return config


def _is_paused(graph, config) -> bool:
    return "human_review" in graph.get_state(config).next


# ---------------------------------------------------------------------------
# Graph behaviour
# ---------------------------------------------------------------------------
class TestRouting:
    def test_normal_order_exits_without_planning(self, graph, llm):
        config = _start(graph, _normal_order(), "normal")
        state = graph.get_state(config)

        assert state.next == ()
        assert state.values["disruption_detected"] is False
        assert "mitigation_options" not in state.values
        assert "execution_payload" not in state.values
        assert llm.prompts == []

    def test_disrupted_order_produces_options_and_pauses(self, graph, llm):
        config = _start(graph, _delayed_order(), "disrupted")
        state = graph.get_state(config)

        assert state.values["disruption_detected"] is True
        assert len(state.values["mitigation_options"]) == 3
        assert state.values["requires_human"] is True  # CRITICAL severity
        assert _is_paused(graph, config)
        assert "execution_payload" not in state.values

    def test_low_severity_high_confidence_auto_resolves(self, monkeypatch, graph):
        _install_fakes(monkeypatch, FakeLLM(severity="LOW"))
        config = _start(
            graph,
            _delayed_order(
                Current_Shipping_Quote_USD=10_000.0,
                Current_Mitigation_Action="Expedited Air Freight",
            ),
            "auto",
        )
        state = graph.get_state(config)

        assert state.next == ()
        assert state.values["requires_human"] is False
        assert state.values["execution_payload"]["auto_resolved"] is True


def _opt(action, reduction, confidence):
    return {
        "action": action,
        "description": action,
        "estimated_delay_reduction_days": reduction,
        "confidence": confidence,
        "rationale": "canned",
    }


class TestRanking:
    def test_supplied_cost_avoids_decorative_model_prediction(self, monkeypatch, graph):
        _, cost_model = _install_fakes(
            monkeypatch,
            FakeLLM(
                severity="MEDIUM",
                options=[
                    _opt("Re-routing", 2.0, 0.8),
                    _opt("Standard Shipping", 0.0, 0.8),
                ],
            ),
        )
        config = _start(graph, _delayed_order(), "factual-cost-baseline")
        analysis = graph.get_state(config).values["cost_analysis"]
        options = {item["action"]: item for item in analysis["options"]}

        assert cost_model.predict.call_count == 0
        assert analysis["baseline_cost_source"] == "input:Shipping_Cost_USD"
        assert analysis["current_cost"] == pytest.approx(10_000.0)
        assert analysis["model_reference_cost"] is None
        assert analysis["scenario_cost_method"] == "known_current_action_only_alternatives_unpriced"
        assert options["Standard Shipping"]["estimated_total_cost"] == pytest.approx(10_000.0)
        assert options["Re-routing"]["estimated_total_cost"] is None
        assert options["Re-routing"]["cost_estimate_basis"] == "unpriced_policy_only"
        assert options["Re-routing"]["requires_hitl"] is True

    def test_model_baseline_is_used_when_observed_cost_is_missing(self, monkeypatch, graph):
        _install_fakes(
            monkeypatch,
            FakeLLM(
                severity="MEDIUM",
                options=[_opt("Standard Shipping", 0.0, 0.8)],
            ),
        )
        order = _delayed_order(Shipping_Cost_USD=None)
        config = _start(graph, order, "model-cost-baseline")
        analysis = graph.get_state(config).values["cost_analysis"]

        assert analysis["baseline_cost_source"] == "historical_policy_mixture_model_estimate"
        assert analysis["observed_shipping_cost"] is None
        assert analysis["current_cost"] == pytest.approx(12_000.0)
        assert analysis["model_reference_cost"] == pytest.approx(12_000.0)
        assert analysis["baseline_action"] == "Unknown"
        assert analysis["options"][0]["estimated_total_cost"] is None
        assert graph.get_state(config).values["requires_human"] is True

    def test_model_reference_does_not_inherit_historical_action(self, monkeypatch, graph):
        _install_fakes(
            monkeypatch,
            FakeLLM(
                severity="MEDIUM",
                options=[
                    _opt("Expedited Air Freight", 2.0, 0.8),
                    _opt("Standard Shipping", 0.0, 0.8),
                ],
            ),
        )
        order = _delayed_order(
            Shipping_Cost_USD=None,
            Mitigation_Action_Taken="Expedited Air Freight",
        )
        config = _start(graph, order, "model-reference-historical-action")
        analysis = graph.get_state(config).values["cost_analysis"]
        options = {item["action"]: item for item in analysis["options"]}

        assert analysis["baseline_action"] == "Unknown"
        assert options["Standard Shipping"]["estimated_total_cost"] is None
        assert options["Expedited Air Freight"]["estimated_total_cost"] is None

    def test_historical_action_is_not_charged_twice(self, monkeypatch, graph):
        _install_fakes(
            monkeypatch,
            FakeLLM(
                severity="MEDIUM",
                options=[
                    _opt("Expedited Air Freight", 2.0, 0.8),
                    _opt("Standard Shipping", 0.0, 0.8),
                ],
            ),
        )
        order = _delayed_order(
            Shipping_Cost_USD=12_325.20,
            Mitigation_Action_Taken="Expedited Air Freight",
        )
        config = _start(graph, order, "historical-action-cost")
        analysis = graph.get_state(config).values["cost_analysis"]
        options = {item["action"]: item for item in analysis["options"]}

        assert analysis["baseline_action"] == "Expedited Air Freight"
        assert options["Expedited Air Freight"]["estimated_total_cost"] == pytest.approx(
            12_325.20
        )
        assert options["Standard Shipping"]["estimated_total_cost"] is None

    def test_explicit_untreated_baseline_ignores_historical_action(self, monkeypatch, graph):
        _install_fakes(
            monkeypatch,
            FakeLLM(
                severity="MEDIUM",
                options=[
                    _opt("Expedited Air Freight", 2.0, 0.8),
                    _opt("Standard Shipping", 0.0, 0.7),
                ],
            ),
        )
        order = _delayed_order(
            Baseline_Shipping_Cost_USD=1_000.0,
            Shipping_Cost_USD=12_500.0,
            Mitigation_Action_Taken="Expedited Air Freight",
        )
        config = _start(graph, order, "explicit-baseline-cost")
        analysis = graph.get_state(config).values["cost_analysis"]

        assert analysis["baseline_action"] == "Standard Shipping"
        assert analysis["input_cost_field"] == "Baseline_Shipping_Cost_USD"
        options = {item["action"]: item for item in analysis["options"]}
        assert options["Standard Shipping"]["estimated_total_cost"] == pytest.approx(
            1_000.0
        )
        assert options["Expedited Air Freight"]["estimated_total_cost"] is None

    def test_current_quote_requires_exact_current_action(self, monkeypatch, graph):
        _install_fakes(monkeypatch, FakeLLM(severity="MEDIUM"))
        order = _delayed_order(Current_Shipping_Quote_USD=5_000.0)

        with pytest.raises(agent.WorkflowInputError, match="Current_Mitigation_Action"):
            _start(graph, order, "invalid-current-quote")

    def test_delay_recovery_beats_confident_do_nothing_on_critical_product(self, monkeypatch, graph):
        _install_fakes(
            monkeypatch,
            FakeLLM(
                severity="HIGH",
                options=[
                    _opt("Delay Accepted", 0.0, 0.95),
                    _opt("Re-routing", 3.3, 0.78),
                    _opt("Standard Shipping", 0.0, 0.4),
                ],
            ),
        )
        order = _delayed_order(Product_Category="Pharmaceuticals", Delay_Days=16)
        config = _start(graph, order, "rank-recovery")

        assert graph.get_state(config).values["recommended_action"] == "Re-routing"

    def test_short_delay_does_not_justify_expensive_upgrade(self, monkeypatch, graph):
        _install_fakes(
            monkeypatch,
            FakeLLM(
                severity="MEDIUM",
                options=[
                    _opt("Expedited Air Freight", 0.8, 0.55),
                    _opt("Standard Shipping", 0.0, 0.55),
                ],
            ),
        )
        order = _delayed_order(
            Product_Category="Auto Parts", Delay_Days=1, Shipping_Cost_USD=2000.0
        )
        config = _start(graph, order, "short-delay")

        assert graph.get_state(config).values["recommended_action"] == "Standard Shipping"

    def test_unpriced_alternative_requires_review(self, monkeypatch, graph):
        _install_fakes(
            monkeypatch,
            FakeLLM(
                severity="HIGH",
                options=[
                    _opt("Expedited Air Freight", 6.0, 0.9),
                    _opt("Standard Shipping", 0.0, 0.3),
                ],
            ),
        )
        order = _delayed_order(
            Product_Category="Pharmaceuticals", Delay_Days=7, Shipping_Cost_USD=2000.0
        )
        config = _start(graph, order, "cost-ratio")
        state = graph.get_state(config)
        best = state.values["cost_analysis"]["options"][0]

        assert best["action"] == "Expedited Air Freight"
        assert best["cost_delta"] is None
        assert best["cost_estimate_basis"] == "unpriced_policy_only"
        assert state.values["requires_human"] is True
        assert _is_paused(graph, config)

    def test_do_nothing_on_late_critical_product_requires_review(self, monkeypatch, graph):
        _install_fakes(
            monkeypatch,
            FakeLLM(
                severity="HIGH",
                options=[_opt("Standard Shipping", 0.0, 0.9), _opt("Re-routing", 0.0, 0.2)],
            ),
        )
        order = _delayed_order(Product_Category="Pharmaceuticals", Delay_Days=3)
        config = _start(graph, order, "noop-critical")
        state = graph.get_state(config)

        assert state.values["recommended_action"] == "Standard Shipping"
        assert state.values["requires_human"] is True
        assert _is_paused(graph, config)

    def test_do_nothing_on_low_criticality_product_auto_resolves(self, monkeypatch, graph):
        _install_fakes(
            monkeypatch,
            FakeLLM(
                severity="MEDIUM",
                options=[_opt("Standard Shipping", 0.0, 0.9), _opt("Re-routing", 0.0, 0.2)],
            ),
        )
        order = _delayed_order(Product_Category="Textiles", Delay_Days=3)
        config = _start(graph, order, "noop-textiles")
        state = graph.get_state(config)

        assert state.values["requires_human"] is False
        assert state.next == ()


class TestHumanReview:
    def test_approve_without_action_keeps_recommendation(self, graph, llm):
        config = _start(graph, _delayed_order(), "approve-default")
        recommended = graph.get_state(config).values["recommended_action"]

        result = graph.invoke(
            Command(resume={"approved": True, "action": None, "reviewer": "r"}),
            config=config,
        )

        assert result["human_approved"] is True
        assert result["final_decision"] == recommended
        assert result["execution_payload"]["decision"] == recommended
        assert recommended != "Standard Shipping"

    def test_approve_with_explicit_action_overrides(self, graph, llm):
        config = _start(graph, _delayed_order(), "approve-override")

        result = graph.invoke(
            Command(resume={"approved": True, "action": "Re-routing", "reviewer": "r"}),
            config=config,
        )

        assert result["final_decision"] == "Re-routing"
        assert result["execution_payload"]["decision"] == "Re-routing"

    def test_rejection_does_not_execute(self, graph, llm):
        config = _start(graph, _delayed_order(), "reject")

        result = graph.invoke(
            Command(resume={"approved": False, "action": None, "reviewer": "r"}),
            config=config,
        )

        assert result["human_approved"] is False
        assert result["final_decision"].startswith("ESCALATED")
        assert "execution_payload" not in result
        assert graph.get_state(config).next == ()
        assert not any(entry["agent"] == "ACTION_EXECUTOR" for entry in result["audit_log"])


class TestRobustness:
    def test_llm_failure_uses_fallback_options(self, monkeypatch, graph):
        _install_fakes(monkeypatch, FakeLLM(fail=True))
        config = _start(graph, _delayed_order(), "llm-down")
        state = graph.get_state(config)

        assert state.values["disruption_detected"] is True
        assert len(state.values["mitigation_options"]) == 3
        assert state.values["recommended_action"] in {
            "Expedited Air Freight",
            "Re-routing",
            "Standard Shipping",
        }
        assert state.values["risk_assessment"]["reasoning"].startswith("Rule-based fallback")

    def test_prompts_use_observed_delay_not_raw_delay_days(self, graph, llm):
        # Delay_Days says 2 but the lead-time overrun is 9 days; detection uses 9.
        order = _delayed_order(
            Delay_Days=2,
            Scheduled_Lead_Time_Days=10,
            Actual_Lead_Time_Days=19,
        )
        _start(graph, order, "delay-consistency")

        assert len(llm.prompts) == 2  # risk assessment + mitigation planning
        for prompt in llm.prompts:
            assert "Current Delay" in prompt
            delay_line = next(line for line in prompt.splitlines() if "Current Delay" in line)
            assert "9.0 days" in delay_line


# ---------------------------------------------------------------------------
# API behaviour against the real graph
# ---------------------------------------------------------------------------
@pytest.fixture()
def client(monkeypatch, llm, graph):
    import main

    monkeypatch.setattr(agent, "get_graph", lambda: graph)
    return TestClient(main.app)  # no `with`: skip lifespan artifact loading


class TestApprovalApi:
    def _resolve(self, client, order_id="api-1"):
        resp = client.post("/resolve", json={"order": _delayed_order(), "order_id": order_id})
        assert resp.status_code == 200
        assert resp.json()["status"] == "pending_approval"
        return order_id

    def test_approve_resolves(self, client):
        thread_id = self._resolve(client)
        resp = client.post(f"/approve/{thread_id}", json={"approved": True, "reviewer": "r"})

        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "resolved"
        assert body["result"]["execution_payload"]["decision"] != "Standard Shipping"

    def test_reject_returns_rejected(self, client):
        thread_id = self._resolve(client, "api-2")
        resp = client.post(f"/approve/{thread_id}", json={"approved": False, "reviewer": "r"})

        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "rejected"
        assert not body["result"].get("execution_payload")

    def test_rejection_after_reused_thread_id_shows_no_stale_payload(self, client):
        thread_id = self._resolve(client, "api-stale")
        client.post(f"/approve/{thread_id}", json={"approved": True, "reviewer": "r"})
        self._resolve(client, thread_id)

        body = client.post(
            f"/approve/{thread_id}", json={"approved": False, "reviewer": "r"}
        ).json()

        assert body["status"] == "rejected"
        assert not body["result"].get("execution_payload")

    def test_unknown_thread_returns_404(self, client):
        resp = client.post("/approve/does-not-exist", json={"approved": True, "reviewer": "r"})
        assert resp.status_code == 404

    def test_reused_thread_id_still_reports_pending(self, client):
        # First run completes (approved), second run with the same id pauses again.
        thread_id = self._resolve(client, "api-reuse")
        client.post(f"/approve/{thread_id}", json={"approved": True, "reviewer": "r"})

        resp = client.post("/resolve", json={"order": _delayed_order(), "order_id": thread_id})

        assert resp.json()["status"] == "pending_approval"

    def test_second_decision_on_same_thread_returns_404(self, client):
        thread_id = self._resolve(client, "api-3")
        first = client.post(f"/approve/{thread_id}", json={"approved": True, "reviewer": "r"})
        second = client.post(f"/approve/{thread_id}", json={"approved": True, "reviewer": "r"})

        assert first.status_code == 200
        assert second.status_code == 404
