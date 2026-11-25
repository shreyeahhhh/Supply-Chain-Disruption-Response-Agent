"""Structured schemas used for LLM responses and cost ranking."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class RiskAssessmentSchema(BaseModel):
    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    reasoning: str = Field(..., max_length=700)
    key_risk_factor: str = Field(..., max_length=250)


class MitigationOptionSchema(BaseModel):
    action: str
    description: str
    estimated_delay_reduction_days: float = Field(ge=0)
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str


class MitigationPlanSchema(BaseModel):
    options: list[MitigationOptionSchema] = Field(..., min_length=1, max_length=5)


class CostOptionResult(BaseModel):
    action: str
    estimated_total_cost: float | None
    cost_delta: float | None
    cost_estimate_basis: Literal["known_current_action", "unpriced_policy_only"]
    policy_cost_index: float
    confidence: float
    estimated_delay_reduction_days: float = 0.0
    utility: float = 0.0
    requires_hitl: bool = False
