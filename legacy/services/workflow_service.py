"""LangGraph orchestration and API-facing workflow operations."""

from __future__ import annotations

import logging
import math
import operator
from datetime import datetime, timezone
from typing import Annotated, Any, TypedDict

from config.constants import (
    CONFIDENCE_THRESHOLD,
    COST_MULTIPLIERS,
    CRITICAL_PRODUCT_THRESHOLD,
    NO_RECOVERY_ACTIONS,
    RECOVERY_REFERENCE_DAYS,
    UTILITY_ALPHA,
    UTILITY_BETA,
    UTILITY_GAMMA,
)
from models.llm_schemas import (
    CostOptionResult,
    MitigationPlanSchema,
    RiskAssessmentSchema,
)
from services import feature_service, llm_service, model_service, retrieval_service

try:
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.graph import END, StateGraph
    from langgraph.types import Command, interrupt

    _LANGGRAPH_AVAILABLE = True
    _LANGGRAPH_IMPORT_ERROR: str | None = None
except ImportError as exc:
    MemorySaver = None  # type: ignore[assignment,misc]
    StateGraph = None  # type: ignore[assignment,misc]
    END = None  # type: ignore[assignment]
    Command = None  # type: ignore[assignment,misc]
    interrupt = None  # type: ignore[assignment,misc]
    _LANGGRAPH_AVAILABLE = False
    _LANGGRAPH_IMPORT_ERROR = repr(exc)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(name)-24s  %(levelname)-7s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("supply_chain_genai_agent")

if not _LANGGRAPH_AVAILABLE:
    logger.warning(
        "LangGraph imports failed: %s. Workflow execution is unavailable.",
        _LANGGRAPH_IMPORT_ERROR,
    )


class WorkflowServiceError(RuntimeError):
    """Base exception for workflow operations exposed through the API."""


class WorkflowUnavailableError(WorkflowServiceError):
    """Raised when required orchestration dependencies are unavailable."""


class PendingApprovalNotFoundError(WorkflowServiceError):
    """Raised when a workflow thread is not currently awaiting approval."""


class WorkflowConflictError(WorkflowServiceError):
    """Raised for a genuine workflow state conflict."""


class WorkflowInputError(WorkflowServiceError):
    """Raised when an order contains an invalid cross-field input contract."""


class WorkflowExecutionError(WorkflowServiceError):
    """Raised when graph invocation fails."""


class SupplyChainState(TypedDict, total=False):
    order: dict
    order_id: str
    replay_mode: bool

    disruption_detected: bool
    disruption_probability: float
    disruption_type: str
    active_exception: bool
    detection_source: str
    early_warning_risk_band: str
    exception_signals: list[str]

    risk_assessment: dict
    risk_score: float
    mitigation_options: list[dict]
    cost_analysis: dict
    recommended_action: str
    confidence: float

    requires_human: bool
    human_approved: bool
    final_decision: str
    execution_payload: dict

    audit_log: Annotated[list[dict], operator.add]
    reasoning_trace: Annotated[list[str], operator.add]


def _ts() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _audit(
    agent: str,
    order_id: str,
    message: str,
    data: dict | None = None,
) -> dict:
    return {
        "timestamp": _ts(),
        "agent": agent,
        "order_id": order_id,
        "message": message,
        "data": data or {},
    }


def detect_exception(state: SupplyChainState) -> dict:
    """Detect active exceptions and expose classifier output as early-warning context."""
    order_id = state["order_id"]
    order = feature_service.enrich_order(state["order"])

    classifier = model_service.load_disruption_classifier()
    features = feature_service.classifier_feature_frame(order)
    probability = float(classifier.predict_proba(features)[0][1])

    raw_event = state["order"].get("Disruption_Event")
    replay_mode = bool(
        state.get("replay_mode", feature_service.is_replay_mode_enabled())
    )
    rule_hit = (
        feature_service.has_disruption_event(raw_event) if replay_mode else False
    )
    normalized_event = feature_service.normalize_disruption_event(raw_event)
    if rule_hit:
        probability = max(probability, 0.85)

    exception_signals = feature_service.operational_exception_signals(order)
    ops_hit = bool(exception_signals)
    classifier_hit = probability >= model_service.DISRUPTION_PROB_THRESHOLD
    classifier_triggered = (
        classifier_hit and model_service.CLASSIFIER_CAN_TRIGGER_RESOLUTION
    )

    disrupted = ops_hit or rule_hit or classifier_triggered
    risk_band = feature_service.early_warning_band(probability, order)
    if disrupted and rule_hit:
        disruption_type = str(normalized_event)
    elif disrupted:
        disruption_type = feature_service.infer_disruption_type(order)
    else:
        disruption_type = "None"

    if rule_hit:
        detection_source = "historical_replay_label"
    elif ops_hit:
        detection_source = "observed_operational_signal"
    elif classifier_triggered:
        detection_source = "classifier_threshold"
    else:
        detection_source = "early_warning_risk_prior"

    logger.info(
        "[DETECTOR] %s probability=%.3f band=%s source=%s "
        "ops_hit=%s rule_hit=%s replay_mode=%s result=%s",
        order_id,
        probability,
        risk_band,
        detection_source,
        ops_hit,
        rule_hit,
        replay_mode,
        "DISRUPTED" if disrupted else "NORMAL",
    )
    return feature_service.to_python(
        {
            "order": order,
            "disruption_detected": bool(disrupted),
            "disruption_probability": round(float(probability), 4),
            "disruption_type": disruption_type,
            "active_exception": bool(disrupted),
            "detection_source": detection_source,
            "early_warning_risk_band": risk_band,
            "exception_signals": exception_signals,
            "audit_log": [
                _audit(
                    "EXCEPTION_DETECTOR",
                    order_id,
                    f"{'DISRUPTION DETECTED' if disrupted else 'No disruption'} "
                    f"(prob={probability:.3f}, band={risk_band}, "
                    f"source={detection_source})",
                    {
                        "probability": float(probability),
                        "risk_band": risk_band,
                        "detection_source": detection_source,
                        "exception_signals": exception_signals,
                        "classifier_trigger_enabled": bool(
                            model_service.CLASSIFIER_CAN_TRIGGER_RESOLUTION
                        ),
                        "classifier_trigger_requested": bool(
                            model_service.CLASSIFIER_TRIGGER_REQUESTED
                        ),
                        "classifier_threshold_constraints_met": bool(
                            model_service.CLASSIFIER_THRESHOLD_CONSTRAINTS_MET
                        ),
                        "classifier_uses_leakage_safe_features": bool(
                            model_service.CLASSIFIER_USES_LEAKAGE_SAFE_FEATURES
                        ),
                        "classifier_threshold_hit": bool(classifier_hit),
                        "rule_triggered": bool(rule_hit),
                        "ops_triggered": bool(ops_hit),
                        "replay_mode": bool(replay_mode),
                        "type": disruption_type,
                    },
                )
            ],
            "reasoning_trace": [
                f"[DETECTOR] Order {order_id}: prob={probability:.3f}, "
                f"band={risk_band}, source={detection_source}, "
                f"signals={exception_signals or 'none'}, type={disruption_type}"
            ],
        }
    )


def assess_risk(state: SupplyChainState) -> dict:
    """Compute business risk and ask the LLM for structured severity."""
    order_id = state["order_id"]
    order = state["order"]

    geo = feature_service.safe_float(order, "Geopolitical_Risk_Index")
    weather = feature_service.safe_float(order, "Weather_Severity_Index")
    product_criticality = model_service.PRODUCT_CRITICALITY_MAP.get(
        order.get("Product_Category", ""), 0.5
    )
    route_risk = model_service.ROUTE_RISK_MAP.get(order.get("Route_Type", ""), 0.5)
    delay = feature_service.safe_float(
        order,
        "observed_delay_days",
        feature_service.safe_float(order, "Delay_Days"),
    )

    score = (
        geo * 0.35
        + (weather / 10.0) * 0.25
        + product_criticality * 0.25
        + route_risk * 0.15
    )
    lane = order.get("lane") or (
        f"{order.get('Origin_City', '?')} -> {order.get('Destination_City', '?')}"
    )
    season_flags = [
        label
        for label, flag in [
            ("typhoon season", order.get("is_typhoon_season")),
            ("peak shipping", order.get("is_peak_shipping")),
            ("lunar new year window", order.get("is_lunar_new_year_window")),
        ]
        if flag
    ]
    season = ", ".join(season_flags) if season_flags else "off-peak"
    order_month = order.get("order_month") or "unknown"

    query = (
        f"{state['disruption_type']} on {order.get('Route_Type')} route from "
        f"{order.get('Origin_City', '')} to {order.get('Destination_City', '')} "
        f"carrying {order.get('Product_Category')} during month {order_month}"
    )
    rag_context = retrieval_service.retrieve_context(query, k=3)
    prompt = (
        "You are a senior supply-chain risk analyst.\n\n"
        "ORDER DETAILS:\n"
        f"  Order ID            : {order_id}\n"
        f"  Disruption Type     : {state['disruption_type']}\n"
        f"  Lane                : {lane}\n"
        f"  Route               : {order.get('Route_Type')}\n"
        f"  Product             : {order.get('Product_Category')}\n"
        f"  Mode                : {order.get('Transportation_Mode')}\n"
        f"  Order Date / Month  : {order.get('Order_Date', 'n/a')} "
        f"(month {order_month})\n"
        f"  Seasonal Context    : {season}\n"
        f"  Current Delay       : {delay} days\n"
        f"  Geopolitical Risk   : {geo}\n"
        f"  Weather Severity    : {weather}\n"
        f"  Lane Disruption Rate: {order.get('lane_disruption_rate', 0.0):.2%}\n"
        f"  Composite Risk Score: {score:.3f}\n\n"
        "HISTORICAL CONTEXT:\n"
        f"{rag_context}\n\n"
        "Consider how the route, lane history, product criticality, and seasonal "
        "context interact. Return severity as exactly one of CRITICAL / HIGH / "
        "MEDIUM / LOW. Explain the reasoning briefly and identify the single most "
        "important risk factor."
    )

    try:
        assessment = (
            llm_service.get_llm()
            .with_structured_output(RiskAssessmentSchema)
            .invoke(prompt)
        )
    except Exception as exc:
        logger.warning("[RISK] LLM call failed (%s). Using rule fallback.", exc)
        severity = (
            "CRITICAL"
            if score > 0.75
            else "HIGH"
            if score > 0.55
            else "MEDIUM"
            if score > 0.35
            else "LOW"
        )
        assessment = RiskAssessmentSchema(
            severity=severity,
            reasoning=(
                "Rule-based fallback because LLM call failed. "
                f"Composite score={score:.3f}."
            ),
            key_risk_factor="composite_risk_score",
        )

    risk_assessment = {
        "severity": assessment.severity,
        "reasoning": assessment.reasoning,
        "key_risk_factor": assessment.key_risk_factor,
        "geo_risk_index": geo,
        "weather_severity": weather,
        "product_criticality": product_criticality,
        "route_risk": route_risk,
        "composite_risk_score": round(score, 4),
    }
    logger.info(
        "[RISK] %s severity=%s score=%.3f",
        order_id,
        assessment.severity,
        score,
    )
    return feature_service.to_python(
        {
            "risk_assessment": risk_assessment,
            "risk_score": round(float(score), 4),
            "audit_log": [
                _audit(
                    "RISK_ASSESSOR",
                    order_id,
                    f"Severity={assessment.severity} score={score:.3f}",
                    risk_assessment,
                )
            ],
            "reasoning_trace": [
                f"[RISK] {order_id}: severity={assessment.severity}, "
                f"score={score:.3f}, key_factor={assessment.key_risk_factor}"
            ],
        }
    )


def plan_mitigation(state: SupplyChainState) -> dict:
    """Ask the LLM for mitigation options grounded in retrieved context."""
    order_id = state["order_id"]
    order = state["order"]
    risk_assessment = state["risk_assessment"]
    lane = order.get("lane") or (
        f"{order.get('Origin_City', '?')} -> {order.get('Destination_City', '?')}"
    )
    order_month = order.get("order_month") or "unknown"

    query = (
        f"Best mitigation for {state['disruption_type']} affecting "
        f"{order.get('Product_Category')} on {order.get('Route_Type')} route "
        f"from {order.get('Origin_City', '')} to {order.get('Destination_City', '')}"
    )
    rag_context = retrieval_service.retrieve_context(query, k=4)
    prompt = (
        "You are a supply-chain mitigation planner.\n\n"
        "SITUATION:\n"
        f"  Disruption   : {state['disruption_type']}\n"
        f"  Severity     : {risk_assessment['severity']}\n"
        f"  Lane         : {lane}\n"
        f"  Route        : {order.get('Route_Type')}\n"
        f"  Mode         : {order.get('Transportation_Mode')}\n"
        f"  Product      : {order.get('Product_Category')} "
        f"(criticality {risk_assessment['product_criticality']:.2f})\n"
        f"  Order Month  : {order_month}\n"
        f"  Current Delay: "
        f"{feature_service.safe_float(order, 'observed_delay_days', feature_service.safe_float(order, 'Delay_Days'))} days\n"
        f"  Lane Disruption Rate: {order.get('lane_disruption_rate', 0.0):.2%}\n\n"
        "HISTORICAL MITIGATION OUTCOMES:\n"
        f"{rag_context}\n\n"
        "Treat historical action/outcome records as observational associations, "
        "not causal evidence that an action will produce the same result.\n"
        "Propose exactly 3 mitigation options ranked best-first. Tailor your "
        "recommendations to the lane, product criticality, and seasonal context. "
        "For each option, use one of these action names exactly: Expedited Air "
        "Freight, Re-routing, Standard Shipping, Delay Accepted. Include estimated "
        "delay reduction, confidence from 0 to 1, and rationale."
    )

    try:
        plan = (
            llm_service.get_llm()
            .with_structured_output(MitigationPlanSchema)
            .invoke(prompt)
        )
        options = [option.model_dump() for option in plan.options]
    except Exception as exc:
        logger.warning("[PLANNER] LLM call failed (%s). Using fallback options.", exc)
        options = [
            {
                "action": "Re-routing",
                "description": (
                    "Divert via an alternative corridor where capacity is available."
                ),
                "estimated_delay_reduction_days": 3.0,
                "confidence": 0.55,
                "rationale": (
                    "Rule fallback: moderate cost and moderate recovery potential."
                ),
            },
            {
                "action": "Expedited Air Freight",
                "description": "Move urgent goods by air to recover the schedule.",
                "estimated_delay_reduction_days": 7.0,
                "confidence": 0.70,
                "rationale": (
                    "Rule fallback: high recovery potential for critical products."
                ),
            },
            {
                "action": "Standard Shipping",
                "description": "Continue with current plan and monitor status.",
                "estimated_delay_reduction_days": 0.0,
                "confidence": 0.40,
                "rationale": (
                    "Rule fallback: lowest incremental cost but no active recovery."
                ),
            },
        ]

    for option in options:
        original_action = option.get("action", "")
        normalized_action = feature_service.normalize_action_name(original_action)
        if normalized_action != original_action:
            option["original_action"] = original_action
            option["action"] = normalized_action

    options.sort(
        key=lambda option: (
            float(option.get("confidence", 0)),
            float(option.get("estimated_delay_reduction_days", 0)),
        ),
        reverse=True,
    )
    top_action = options[0]["action"] if options else "None"
    logger.info(
        "[PLANNER] %s generated %d options top=%s",
        order_id,
        len(options),
        top_action,
    )
    return {
        "mitigation_options": options,
        "audit_log": [
            _audit(
                "MITIGATION_PLANNER",
                order_id,
                f"Generated {len(options)} options; top={top_action}",
                {"options": [option["action"] for option in options]},
            )
        ],
        "reasoning_trace": [
            (
                f"[PLANNER] {order_id}: {len(options)} options. Top={top_action} "
                f"(conf={options[0]['confidence']:.2f})"
            )
            if options
            else f"[PLANNER] {order_id}: no options generated"
        ],
    }


def evaluate_cost(state: SupplyChainState) -> dict:
    """Rank mitigations without inventing counterfactual action prices."""
    order_id = state["order_id"]
    order = state["order"]
    current_quote_action: str | None = None
    if "Current_Shipping_Quote_USD" in order:
        quote_value = feature_service.safe_float(
            order, "Current_Shipping_Quote_USD"
        )
        if not math.isfinite(quote_value) or quote_value <= 0.0:
            raise WorkflowInputError(
                "Current_Shipping_Quote_USD must be a positive finite number."
            )
        raw_current_action = order.get("Current_Mitigation_Action")
        exact_actions = {name.lower(): name for name in COST_MULTIPLIERS}
        current_action_key = str(raw_current_action or "").strip().lower()
        if current_action_key not in exact_actions:
            raise WorkflowInputError(
                "Current_Shipping_Quote_USD requires Current_Mitigation_Action "
                f"to be exactly one of: {', '.join(COST_MULTIPLIERS)}."
            )
        current_quote_action = exact_actions[current_action_key]

    current_cost = 0.0
    current_cost_field: str | None = None
    for field_name in (
        "Baseline_Shipping_Cost_USD",
        "Current_Shipping_Quote_USD",
        "Shipping_Cost_USD",
    ):
        candidate = feature_service.safe_float(order, field_name)
        if candidate > 0.0:
            current_cost = candidate
            current_cost_field = field_name
            break
    options = state.get("mitigation_options", [])
    risk_assessment = state["risk_assessment"]
    criticality = float(risk_assessment.get("product_criticality", 0.5))
    current_delay = max(
        feature_service.safe_float(
            order,
            "observed_delay_days",
            feature_service.safe_float(order, "Delay_Days"),
        ),
        0.0,
    )

    if current_cost > 0.0:
        baseline_cost = current_cost
        baseline_source = f"input:{current_cost_field}"
        model_reference_cost: float | None = None
    else:
        cost_model = model_service.load_cost_predictor()
        baseline_features = feature_service.cost_feature_frame(order)
        model_reference_cost = max(
            float(cost_model.predict(baseline_features)[0]), 0.0
        )
        baseline_cost = model_reference_cost
        baseline_source = "historical_policy_mixture_model_estimate"

    if current_cost_field is None:
        baseline_action = "Unknown"
        baseline_action_source = "unknown_no_observed_cost"
    elif current_cost_field == "Baseline_Shipping_Cost_USD":
        baseline_action = "Standard Shipping"
        baseline_action_source = "explicit_untreated_baseline"
    elif current_cost_field == "Current_Shipping_Quote_USD":
        baseline_action = current_quote_action or "Unknown"
        baseline_action_source = "explicit_current_quote_action"
    else:
        raw_baseline_action = (
            order.get("Current_Mitigation_Action")
            or order.get("Mitigation_Action_Taken")
            or "Standard Shipping"
        )
        baseline_action = feature_service.normalize_action_name(raw_baseline_action)
        baseline_action_source = (
            "input_action"
            if order.get("Current_Mitigation_Action")
            or order.get("Mitigation_Action_Taken")
            else "standard_shipping_assumption"
        )
    baseline_multiplier = (
        COST_MULTIPLIERS[baseline_action]
        if baseline_action in COST_MULTIPLIERS
        else 1.0
    )
    maximum_policy_increment = max(max(COST_MULTIPLIERS.values()) - 1.0, 1.0)

    evaluated: list[dict[str, Any]] = []
    for option in options:
        raw_action = option.get("action", "")
        action, multiplier = feature_service.action_multiplier(raw_action)
        if action != raw_action:
            option["original_action"] = raw_action
            option["action"] = action
        relative_multiplier = multiplier / baseline_multiplier
        known_current_action = (
            current_cost > 0.0
            and baseline_action in COST_MULTIPLIERS
            and action == baseline_action
        )
        scenario_cost = baseline_cost if known_current_action else None
        scenario_delta = 0.0 if known_current_action else None
        policy_cost_pressure = min(
            max(relative_multiplier - 1.0, 0.0) / maximum_policy_increment,
            1.0,
        )
        reduction = max(
            float(option.get("estimated_delay_reduction_days", 0.0)), 0.0
        )
        recovery = min(
            min(reduction, current_delay) / RECOVERY_REFERENCE_DAYS,
            1.0,
        )
        utility = (
            UTILITY_ALPHA * float(option.get("confidence", 0.5))
            + UTILITY_GAMMA * criticality * recovery
            - UTILITY_BETA * policy_cost_pressure
        )
        evaluated.append(
            CostOptionResult(
                action=action,
                estimated_total_cost=(
                    round(scenario_cost, 2) if scenario_cost is not None else None
                ),
                cost_delta=(
                    round(scenario_delta, 2) if scenario_delta is not None else None
                ),
                cost_estimate_basis=(
                    "known_current_action"
                    if known_current_action
                    else "unpriced_policy_only"
                ),
                policy_cost_index=round(relative_multiplier, 4),
                confidence=float(option.get("confidence", 0.5)),
                estimated_delay_reduction_days=reduction,
                utility=round(utility, 4),
                requires_hitl=not known_current_action,
            ).model_dump()
        )

    evaluated.sort(key=lambda item: item["utility"], reverse=True)
    best = evaluated[0] if evaluated else {}
    best_action = best.get("action", "None")
    best_confidence = float(best.get("confidence", 0.0))
    no_recovery_on_critical = (
        best_action in NO_RECOVERY_ACTIONS
        and current_delay > 0
        and criticality >= CRITICAL_PRODUCT_THRESHOLD
    )
    requires_human = (
        bool(best.get("requires_hitl", False))
        or best_confidence < CONFIDENCE_THRESHOLD
        or risk_assessment["severity"] == "CRITICAL"
        or no_recovery_on_critical
    )
    cost_analysis = {
        "current_cost": baseline_cost,
        "observed_shipping_cost": current_cost if current_cost > 0.0 else None,
        "input_cost_field": current_cost_field,
        "model_reference_cost": model_reference_cost,
        "baseline_cost_source": baseline_source,
        "baseline_action": baseline_action,
        "baseline_action_source": baseline_action_source,
        "scenario_cost_method": "known_current_action_only_alternatives_unpriced",
        "counterfactual_action_prices_available": False,
        "policy_cost_index_is_heuristic": True,
        "options": evaluated,
        "ranking_method": (
            f"utility(alpha={UTILITY_ALPHA}, beta={UTILITY_BETA}, "
            f"gamma={UTILITY_GAMMA})"
        ),
    }
    best_delta = best.get("cost_delta")
    best_delta_text = "unpriced" if best_delta is None else f"{best_delta:,.0f}"
    logger.info(
        "[COST] %s best=%s delta=%s HITL=%s",
        order_id,
        best_action,
        best_delta_text,
        requires_human,
    )
    return feature_service.to_python(
        {
            "cost_analysis": cost_analysis,
            "recommended_action": best_action,
            "confidence": float(best_confidence),
            "requires_human": bool(requires_human),
            "audit_log": [
                _audit(
                    "COST_EVALUATOR",
                    order_id,
                    f"Best={best_action} delta={best_delta_text} "
                    f"HITL={requires_human}",
                    cost_analysis,
                )
            ],
            "reasoning_trace": [
                f"[COST] {order_id}: best={best_action}, "
                f"delta={best_delta_text}, "
                f"utility={float(best.get('utility', 0)):.3f}, "
                f"HITL={requires_human}"
            ],
        }
    )


def human_review(state: SupplyChainState) -> dict:
    """Pause for approval when the risk/cost policy requires HITL."""
    order_id = state["order_id"]
    summary = {
        "order_id": order_id,
        "disruption": state["disruption_type"],
        "severity": state["risk_assessment"]["severity"],
        "recommended_action": state["recommended_action"],
        "cost_options": state["cost_analysis"]["options"],
        "confidence": state["confidence"],
        "reasoning_so_far": state.get("reasoning_trace", []),
    }
    human_input = interrupt(
        value={
            "message": "High-risk exception requires human approval.",
            "summary": summary,
        }
    )
    if not isinstance(human_input, dict):
        logger.warning(
            "[HITL] Unexpected resume payload type: %s",
            type(human_input).__name__,
        )
        human_input = {}
    approved = bool(human_input.get("approved", False))
    final_action = feature_service.normalize_action_name(
        human_input.get("action") or state["recommended_action"]
    )
    logger.info("[HITL] %s approved=%s action=%s", order_id, approved, final_action)
    return {
        "human_approved": approved,
        "final_decision": (
            final_action if approved else "ESCALATED - Awaiting resubmission"
        ),
        "audit_log": [
            _audit(
                "HUMAN_REVIEW",
                order_id,
                f"{'APPROVED' if approved else 'REJECTED'}: {final_action}",
                {"approved": approved, "chosen_action": final_action},
            )
        ],
        "reasoning_trace": [
            f"[HITL] {order_id}: human "
            f"{'approved' if approved else 'rejected'} -> {final_action}"
        ],
    }


def execute_action(state: SupplyChainState) -> dict:
    """Build the final ERP/TMS write-back payload."""
    order_id = state["order_id"]
    final = (
        state.get("final_decision")
        or state.get("recommended_action")
        or "NO_ACTION"
    )
    selected = next(
        (
            option
            for option in state.get("cost_analysis", {}).get("options", [])
            if option.get("action") == final
        ),
        None,
    )
    payload = {
        "order_id": order_id,
        "decision": final,
        "auto_resolved": not state.get("requires_human", False),
        "cost_delta_usd": selected["cost_delta"] if selected else None,
        "confidence": state.get("confidence", 0.0),
        "severity": state.get("risk_assessment", {}).get("severity", "UNKNOWN"),
        "resolved_at": _ts(),
        "system": "SUPPLY_CHAIN_GENAI_AGENT",
    }
    logger.info(
        "[EXECUTE] %s action=%s auto=%s",
        order_id,
        final,
        payload["auto_resolved"],
    )
    payload_delta = payload["cost_delta_usd"]
    payload_delta_text = (
        "unpriced" if payload_delta is None else f"${payload_delta:,.0f}"
    )
    return {
        "final_decision": final,
        "execution_payload": payload,
        "audit_log": [
            _audit(
                "ACTION_EXECUTOR",
                order_id,
                f"Executed: {final} auto={payload['auto_resolved']}",
                payload,
            )
        ],
        "reasoning_trace": [
            f"[EXECUTE] {order_id}: {final} executed. "
            f"Auto-resolved={payload['auto_resolved']}, "
            f"delta={payload_delta_text}"
        ],
    }


def _route_after_detection(state: SupplyChainState) -> str:
    return "disrupted" if state.get("disruption_detected", False) else "no_disruption"


def _route_after_cost(state: SupplyChainState) -> str:
    return "human_review" if state.get("requires_human", False) else "execute_action"


def _route_after_review(state: SupplyChainState) -> str:
    return "execute_action" if state.get("human_approved", False) else "rejected"


def _require_langgraph() -> None:
    if not _LANGGRAPH_AVAILABLE:
        raise WorkflowUnavailableError(
            "LangChain/LangGraph dependencies are not installed."
        )


def build_graph():
    """Build an uncompiled supply-chain workflow graph."""
    _require_langgraph()
    graph = StateGraph(SupplyChainState)
    graph.add_node("detect_exception", detect_exception)
    graph.add_node("assess_risk", assess_risk)
    graph.add_node("plan_mitigation", plan_mitigation)
    graph.add_node("evaluate_cost", evaluate_cost)
    graph.add_node("human_review", human_review)
    graph.add_node("execute_action", execute_action)

    graph.set_entry_point("detect_exception")
    graph.add_conditional_edges(
        "detect_exception",
        _route_after_detection,
        {"no_disruption": END, "disrupted": "assess_risk"},
    )
    graph.add_edge("assess_risk", "plan_mitigation")
    graph.add_edge("plan_mitigation", "evaluate_cost")
    graph.add_conditional_edges(
        "evaluate_cost",
        _route_after_cost,
        {"human_review": "human_review", "execute_action": "execute_action"},
    )
    graph.add_conditional_edges(
        "human_review",
        _route_after_review,
        {"execute_action": "execute_action", "rejected": END},
    )
    graph.add_edge("execute_action", END)
    return graph


def compile_graph():
    """Compile a graph with an in-memory thread-aware checkpointer."""
    _require_langgraph()
    return build_graph().compile(checkpointer=MemorySaver())


_graph = None


def get_graph():
    """Return the process-wide graph used by HTTP requests."""
    global _graph
    if _graph is None:
        _graph = compile_graph()
    return _graph


def reset_graph() -> None:
    """Clear the process graph, primarily for controlled tests and shutdowns."""
    global _graph
    _graph = None


def _initial_state(
    order: dict[str, Any],
    order_id: str,
    replay_mode: bool,
) -> SupplyChainState:
    return {
        "order": order,
        "order_id": order_id,
        "replay_mode": replay_mode,
        # Clear any output from an earlier run using the same thread id.
        "human_approved": False,
        "final_decision": "",
        "execution_payload": {},
        "audit_log": [],
        "reasoning_trace": [],
    }


def invoke_order(
    order: dict[str, Any],
    order_id: str | None = None,
    replay_mode: bool = False,
    *,
    graph=None,
) -> tuple[dict[str, Any], str, dict[str, dict[str, str]]]:
    """Invoke a graph and return its state, resolved id, and thread config."""
    active_graph = graph or get_graph()
    resolved_order_id = str(
        order_id
        or order.get("Order_ID")
        or f"ORDER-{int(datetime.now(timezone.utc).timestamp())}"
    )
    config = {"configurable": {"thread_id": resolved_order_id}}
    try:
        result = active_graph.invoke(
            _initial_state(order, resolved_order_id, replay_mode),
            config=config,
        )
    except WorkflowServiceError:
        raise
    except Exception as exc:
        logger.exception("Resolve failed for order %s", resolved_order_id)
        raise WorkflowExecutionError(f"Workflow error: {exc}") from exc
    return result, resolved_order_id, config


def resolve_order(
    order: dict[str, Any],
    order_id: str | None = None,
    replay_mode: bool = False,
) -> dict[str, Any]:
    """Run one order and return its raw graph state for Python callers."""
    result, _, _ = invoke_order(
        order,
        order_id=order_id,
        replay_mode=replay_mode,
        graph=compile_graph(),
    )
    return result


def resolve_workflow(
    order: dict[str, Any],
    order_id: str | None = None,
    replay_mode: bool = False,
) -> dict[str, Any]:
    """Run an order using the shared HTTP graph and return the API response shape."""
    graph = get_graph()
    result, resolved_order_id, config = invoke_order(
        order,
        order_id=order_id,
        replay_mode=replay_mode,
        graph=graph,
    )
    if "human_review" in (graph.get_state(config).next or ()):
        return {
            "status": "pending_approval",
            "thread_id": resolved_order_id,
            "order_id": resolved_order_id,
            "disruption_detected": result.get("disruption_detected"),
            "disruption_type": result.get("disruption_type"),
            "severity": (result.get("risk_assessment") or {}).get("severity"),
            "recommended_action": result.get("recommended_action"),
            "confidence": result.get("confidence"),
            "cost_options": (result.get("cost_analysis") or {}).get("options", []),
            "reasoning_trace": result.get("reasoning_trace", []),
        }
    return {
        "status": "resolved",
        "thread_id": resolved_order_id,
        "result": result,
    }


def approve_workflow(
    thread_id: str,
    *,
    approved: bool,
    action: str | None = None,
    reviewer: str | None = None,
) -> dict[str, Any]:
    """Resume a paused workflow with a human decision."""
    graph = get_graph()
    config = {"configurable": {"thread_id": thread_id}}
    if "human_review" not in (graph.get_state(config).next or ()):
        raise PendingApprovalNotFoundError(
            f"No pending approval for thread '{thread_id}'."
        )

    resume_payload = {
        "approved": approved,
        "action": action,
        "reviewer": reviewer,
    }
    try:
        result = graph.invoke(Command(resume=resume_payload), config=config)
    except Exception as exc:
        logger.exception("Approval failed for thread %s", thread_id)
        raise WorkflowExecutionError(f"Resume error: {exc}") from exc

    response_status = "resolved" if result.get("human_approved") else "rejected"
    return {
        "status": response_status,
        "thread_id": thread_id,
        "result": result,
    }


def ensure_required_artifacts() -> dict[str, bool]:
    """Aggregate artifact and dependency readiness across service boundaries."""
    report = model_service.model_artifact_report()
    report.update(retrieval_service.retrieval_artifact_report())
    report.update(
        {
            "langgraph_langchain_installed": _LANGGRAPH_AVAILABLE,
            "replay_mode_enabled": feature_service.is_replay_mode_enabled(),
        }
    )
    return report


def warmup() -> None:
    """Load heavy artifacts and compile the shared graph during app startup."""
    model_service.load_disruption_classifier()
    model_service.load_cost_predictor()
    retrieval_service.load_vector_store()
    retrieval_service.load_hybrid_retriever()
    get_graph()
