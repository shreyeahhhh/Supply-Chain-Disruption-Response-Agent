"""Pydantic request models for the HTTP API."""

from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel, Field, model_validator

from config.constants import VALID_ACTION_NAMES


class OrderRequest(BaseModel):
    order: dict[str, Any] = Field(..., description="Order payload matching CSV columns.")
    order_id: str | None = Field(None, description="Optional override for the order ID.")
    replay_mode: bool = Field(
        False,
        description=(
            "Treat Disruption_Event as a known historical alert. "
            "Use only when replaying historical CSV rows, never for real-time inference."
        ),
    )

    @model_validator(mode="after")
    def validate_current_quote_action(self):
        raw_quote = self.order.get("Current_Shipping_Quote_USD")
        try:
            quote_value = float(raw_quote) if raw_quote is not None else None
        except (TypeError, ValueError):
            raise ValueError("Current_Shipping_Quote_USD must be a positive number.")
        if quote_value is not None and (
            not math.isfinite(quote_value) or quote_value <= 0.0
        ):
            raise ValueError("Current_Shipping_Quote_USD must be a positive number.")
        if quote_value is not None:
            supplied = str(self.order.get("Current_Mitigation_Action") or "").strip()
            valid_by_lower = {name.lower(): name for name in VALID_ACTION_NAMES}
            if supplied.lower() not in valid_by_lower:
                raise ValueError(
                    "Current_Mitigation_Action is required with "
                    "Current_Shipping_Quote_USD and must be exactly one of: "
                    + ", ".join(VALID_ACTION_NAMES)
                )
        return self

    model_config = {
        "json_schema_extra": {
            "example": {
                "order": {
                    "Order_ID": "DEMO-001",
                    "Route_Type": "Suez",
                    "Product_Category": "Pharmaceuticals",
                    "Transportation_Mode": "Sea",
                    "Geopolitical_Risk_Index": 0.82,
                    "Weather_Severity_Index": 7.5,
                    "Inflation_Rate_Pct": 5.2,
                    "Scheduled_Lead_Time_Days": 24,
                    "Base_Lead_Time_Days": 18,
                    "Order_Weight_Kg": 1200,
                    "Baseline_Shipping_Cost_USD": 18500,
                },
                "replay_mode": False,
            }
        }
    }


class ApprovalRequest(BaseModel):
    approved: bool
    action: str | None = Field(
        None,
        description="Action chosen by the human reviewer. Defaults to the recommended action.",
    )
    reviewer: str | None = Field(None, description="Reviewer identifier for audit logs.")


class FeedbackRequest(BaseModel):
    order_id: str
    recommended_action: str
    actual_action: str
    actual_delay_days: float
    actual_cost_usd: float
    predicted_cost_usd: float | None = None
    notes: str = ""
