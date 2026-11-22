"""Inference-time feature engineering and business-value normalization."""

from __future__ import annotations

import logging
import os
from difflib import get_close_matches
from typing import Any

import numpy as np
import pandas as pd

from config.constants import (
    ACTION_ALIASES,
    COST_MULTIPLIERS,
    DISRUPTION_LABEL_MAP,
    NO_DISRUPTION_VALUES,
    VALID_ACTION_NAMES,
)
from services import model_service

logger = logging.getLogger("supply_chain_genai_agent")


def to_python(obj: Any) -> Any:
    """Recursively convert NumPy values to JSON/msgpack-safe Python values."""
    if isinstance(obj, dict):
        return {key: to_python(value) for key, value in obj.items()}
    if isinstance(obj, list):
        return [to_python(value) for value in obj]
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        value = float(obj)
        return None if (np.isnan(value) or np.isinf(value)) else value
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, float) and (np.isnan(obj) or np.isinf(obj)):
        return None
    return obj


def safe_float(values: dict, key: str, default: float = 0.0) -> float:
    value = values.get(key, default)
    try:
        if pd.isna(value):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def normalize_disruption_event(value: Any) -> Any:
    """Normalize no-disruption placeholders to NaN and keep canonical labels."""
    if pd.isna(value):
        return np.nan
    text = str(value).strip()
    if text.lower() in NO_DISRUPTION_VALUES:
        return np.nan
    canonical = {key.lower(): key for key in DISRUPTION_LABEL_MAP}
    return canonical.get(text.lower(), text)


def has_disruption_event(value: Any) -> bool:
    return not pd.isna(normalize_disruption_event(value))


def is_replay_mode_enabled() -> bool:
    """Return True only when historical labels should be treated as known alerts."""
    return os.getenv("SUPPLY_CHAIN_REPLAY_MODE", "0").strip().lower() in {
        "1",
        "true",
        "yes",
        "y",
    }


def operational_exception_signals(order: dict[str, Any]) -> list[str]:
    """Detect observed exception signals that are safe to use in operations."""
    signals: list[str] = []

    raw_delta = safe_float(order, "raw_lead_time_delta_days", np.nan)
    if pd.isna(raw_delta):
        actual_lead_time = safe_float(order, "Actual_Lead_Time_Days", np.nan)
        scheduled_lead_time = safe_float(order, "Scheduled_Lead_Time_Days", np.nan)
        if not pd.isna(actual_lead_time) and not pd.isna(scheduled_lead_time):
            raw_delta = actual_lead_time - scheduled_lead_time

    observed_delay = safe_float(order, "observed_delay_days", np.nan)
    if pd.isna(observed_delay):
        observed_delay = (
            max(float(raw_delta), 0.0)
            if not pd.isna(raw_delta)
            else safe_float(order, "Delay_Days")
        )

    if observed_delay > 0:
        signals.append(f"observed_delay_days={observed_delay:g}")

    status = str(order.get("Delivery_Status", "") or "").strip().lower()
    normal_statuses = {"", "nan", "none", "on time", "ontime", "delivered", "completed"}
    if status and status not in normal_statuses:
        signals.append(f"Delivery_Status={order.get('Delivery_Status')}")

    if not pd.isna(raw_delta) and raw_delta > 0:
        signals.append(f"raw_lead_time_delta_days={raw_delta:g}")

    return signals


def early_warning_band(probability: float, order: dict[str, Any]) -> str:
    """Map weak classifier probability plus domain risk into a watchlist band."""
    composite = safe_float(order, "composite_risk_score")
    lane_rate = safe_float(order, "lane_disruption_rate", 0.0)
    if probability >= 0.40 or composite >= 0.75 or lane_rate >= 0.25:
        return "HIGH_WATCHLIST"
    if probability >= 0.30 or composite >= 0.60 or lane_rate >= 0.18:
        return "ELEVATED"
    if probability >= 0.20 or composite >= 0.45:
        return "GUARDED"
    return "LOW"


def normalize_action_name(action: Any, *, fallback: str = "Standard Shipping") -> str:
    """Normalize LLM action text to one of the supported action names."""
    raw = "" if action is None else str(action).strip()
    if not raw:
        logger.warning("Empty mitigation action received. Falling back to %s.", fallback)
        return fallback

    raw_lower = raw.lower()
    for valid in VALID_ACTION_NAMES:
        if raw_lower == valid.lower():
            return valid

    for alias, valid in ACTION_ALIASES.items():
        if alias in raw_lower:
            logger.info("Normalized mitigation action %r -> %r", raw, valid)
            return valid

    close = get_close_matches(raw, VALID_ACTION_NAMES, n=1, cutoff=0.65)
    if close:
        logger.info("Fuzzy-normalized mitigation action %r -> %r", raw, close[0])
        return close[0]

    logger.warning(
        "Unrecognized mitigation action %r. Expected one of %s. Falling back to %s.",
        raw,
        list(VALID_ACTION_NAMES),
        fallback,
    )
    return fallback


def action_multiplier(action: Any) -> tuple[str, float]:
    """Return normalized action and its relative policy cost index."""
    normalized = normalize_action_name(action)
    return normalized, COST_MULTIPLIERS[normalized]


def estimate_route_cost_percentile(order: dict[str, Any]) -> float:
    """Estimate a route-level shipping-cost percentile from training statistics."""
    if "cost_percentile" in order and not pd.isna(order.get("cost_percentile")):
        return safe_float(order, "cost_percentile", 0.5)

    shipping_cost = safe_float(order, "Shipping_Cost_USD", np.nan)
    if pd.isna(shipping_cost):
        return 0.5

    route = str(order.get("Route_Type", ""))
    stats = model_service.ROUTE_COST_REFERENCE_STATS.get(route) or model_service.ROUTE_COST_REFERENCE_STATS.get(
        "__global__"
    )
    if not stats:
        return 0.5

    points: list[tuple[float, float]] = []
    for pct_key, quantile in [
        ("min", 0.0),
        ("p10", 0.10),
        ("p25", 0.25),
        ("p50", 0.50),
        ("p75", 0.75),
        ("p90", 0.90),
        ("max", 1.0),
    ]:
        if pct_key in stats:
            try:
                points.append((float(stats[pct_key]), quantile))
            except (TypeError, ValueError):
                pass
    points = sorted(set(points), key=lambda item: item[0])
    if len(points) < 2:
        return 0.5
    if shipping_cost <= points[0][0]:
        return points[0][1]
    if shipping_cost >= points[-1][0]:
        return points[-1][1]

    for (cost_lo, pct_lo), (cost_hi, pct_hi) in zip(points, points[1:]):
        if cost_lo <= shipping_cost <= cost_hi:
            if cost_hi == cost_lo:
                return pct_hi
            fraction = (shipping_cost - cost_lo) / (cost_hi - cost_lo)
            return float(pct_lo + fraction * (pct_hi - pct_lo))
    return 0.5


def _extract_temporal_features(order: dict[str, Any]) -> dict[str, int | float]:
    """Derive seasonal and temporal signals from Order_Date when available."""
    defaults = {
        "order_month": 0,
        "order_quarter": 0,
        "is_typhoon_season": 0,
        "is_peak_shipping": 0,
        "is_lunar_new_year_window": 0,
    }
    raw_date = order.get("Order_Date")
    if raw_date is None or (isinstance(raw_date, float) and pd.isna(raw_date)):
        return defaults
    try:
        timestamp = pd.to_datetime(raw_date)
    except (ValueError, TypeError):
        return defaults
    if pd.isna(timestamp):
        return defaults
    month = int(timestamp.month)
    return {
        "order_month": month,
        "order_quarter": int((month - 1) // 3 + 1),
        "is_typhoon_season": int(month in {8, 9, 10}),
        "is_peak_shipping": int(month in {10, 11, 12}),
        "is_lunar_new_year_window": int(month in {1, 2}),
    }


def enrich_order(raw: dict[str, Any]) -> dict[str, Any]:
    """Add engineered fields and one-hot columns required by trained models."""
    order = dict(raw)
    order["Disruption_Event"] = normalize_disruption_event(order.get("Disruption_Event"))

    scheduled_lead_time = safe_float(order, "Scheduled_Lead_Time_Days")
    base_lead_time = safe_float(order, "Base_Lead_Time_Days")
    actual_lead_time = safe_float(order, "Actual_Lead_Time_Days", np.nan)
    delay_days = safe_float(order, "Delay_Days")
    geo = safe_float(order, "Geopolitical_Risk_Index")
    weather = safe_float(order, "Weather_Severity_Index")
    inflation = safe_float(order, "Inflation_Rate_Pct")
    shipping_cost = safe_float(order, "Shipping_Cost_USD")

    if not pd.isna(actual_lead_time):
        raw_delta = actual_lead_time - scheduled_lead_time
        observed_delay = max(raw_delta, 0.0)
    else:
        raw_delta = np.nan
        observed_delay = max(delay_days, 0.0)
    order["raw_lead_time_delta_days"] = raw_delta
    order["observed_delay_days"] = observed_delay
    order["delay_days_delta_vs_raw_delta"] = (
        delay_days - raw_delta if not pd.isna(raw_delta) else 0.0
    )
    order["delay_days_delta_vs_policy"] = delay_days - observed_delay
    order["delay_matches_late_days_policy"] = int(
        abs(order["delay_days_delta_vs_policy"]) < 1e-9
    )

    status = str(order.get("Delivery_Status", "") or "").strip().lower()
    order["delivery_status_late"] = int(
        status
        not in {"", "nan", "none", "on time", "ontime", "delivered", "completed"}
    )
    order["lead_time_buffer"] = scheduled_lead_time - base_lead_time
    order["delay_ratio"] = observed_delay / (scheduled_lead_time + 1e-6)
    order["geo_weather_interaction"] = geo * weather
    order["inflation_risk_component"] = max(inflation, 0.0) / 10.0
    order["composite_risk_score"] = (
        geo * 0.50
        + (weather / 10.0) * 0.30
        + order["inflation_risk_component"] * 0.20
    )
    order["route_risk_score"] = model_service.ROUTE_RISK_MAP.get(
        order.get("Route_Type", ""), 0.5
    )
    order["product_criticality"] = model_service.PRODUCT_CRITICALITY_MAP.get(
        order.get("Product_Category", ""), 0.5
    )
    order["log_shipping_cost"] = np.log1p(shipping_cost)
    order["cost_percentile"] = estimate_route_cost_percentile(order)
    order["air_viable"] = int(order["product_criticality"] >= 0.5 and observed_delay >= 5)
    order.update(_extract_temporal_features(order))

    origin = str(order.get("Origin_City", "")).strip()
    destination = str(order.get("Destination_City", "")).strip()
    order["lane"] = (
        f"{origin} -> {destination}"
        if origin and destination
        else order.get("lane", "")
    )
    lane_rates: dict[str, float] = (
        model_service.FEATURE_CONFIG.get("lane_disruption_rate_map", {}) or {}
    )
    order["lane_disruption_rate"] = float(
        lane_rates.get(order["lane"], lane_rates.get("__global__", 0.0))
    )

    mode = str(order.get("Transportation_Mode", ""))
    order["mode_Sea"] = int(mode == "Sea")
    order["mode_Air"] = int(mode == "Air")

    route = str(order.get("Route_Type", ""))
    for route_name in model_service.ROUTE_RISK_MAP:
        order[f"route_{route_name}"] = int(route == route_name)

    product = str(order.get("Product_Category", ""))
    for product_name in model_service.PRODUCT_CRITICALITY_MAP:
        order[f"product_{product_name}"] = int(product == product_name)

    for feature in model_service.ALL_EXPECTED_FEATURES:
        order.setdefault(feature, 0)
    return to_python(order)


def infer_disruption_type(order: dict[str, Any]) -> str:
    weather = safe_float(order, "Weather_Severity_Index")
    geo = safe_float(order, "Geopolitical_Risk_Index")
    route = str(order.get("Route_Type", ""))
    if weather >= 7:
        return "Severe Weather (Typhoon/Storm)"
    if geo >= 0.65 or route == "Suez":
        return "Geopolitical Conflict (Route Diversion)"
    return "Port Congestion"


def _feature_frame(order: dict[str, Any], features: list[str]) -> pd.DataFrame:
    return pd.DataFrame(
        [{feature: safe_float(order, feature) for feature in features}],
        columns=features,
    )


def classifier_feature_frame(order: dict[str, Any]) -> pd.DataFrame:
    return _feature_frame(order, model_service.CLASSIFIER_FEATURES)


def cost_feature_frame(order: dict[str, Any]) -> pd.DataFrame:
    """Build features for the shipment's factual baseline cost.

    The cost model was trained on observed shipment costs, not counterfactual
    mitigation outcomes. Action scenarios therefore belong in the explicit
    policy multipliers used by the workflow, rather than in this feature frame.
    """
    order_for_cost = dict(order)
    mode = str(order_for_cost.get("Transportation_Mode", "")).strip().lower()
    if mode in {"air", "sea"}:
        order_for_cost["mode_Air"] = int(mode == "air")
        order_for_cost["mode_Sea"] = int(mode == "sea")
    return _feature_frame(order_for_cost, model_service.get_cost_model_features())
