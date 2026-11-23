"""Deterministic Risk Comparison (BRD §5.2; plan §8.6).

Ranks FEASIBLE scenarios only, on cost, lead time and risk, with a data-derived rationale.
It never selects a scenario: selection exists only after a manager's approve decision.
Score = 0.4 x cost_n + 0.3 x lead_n + 0.3 x risk_n (min-max normalised across the feasible set;
all-equal -> 0); lower ranks first; ties broken by scenario_id.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from models.domain import Comparison
from models.enums import ScenarioValidationStatus

DEFAULT_WEIGHTS = {"cost": 0.4, "lead_time": 0.3, "risk": 0.3}


@dataclass(frozen=True)
class RankInput:
    scenario_id: str
    title: str
    validation_status: ScenarioValidationStatus
    total_cost_cents: int
    lead_time_days: int
    latest_delivery_date: str
    risk_score: float
    cited_chunk_ids: tuple[str, ...]


def _norm(values: list[float]) -> list[float]:
    lo, hi = min(values), max(values)
    return [0.0 if hi == lo else (v - lo) / (hi - lo) for v in values]


def compare(run_id: str, budget_seq: int, attempt_in_budget: int, scenarios: list[RankInput], *,
            created_at: datetime, weights: dict[str, float] | None = None) -> Comparison:
    weights = weights or DEFAULT_WEIGHTS
    if set(weights) != set(DEFAULT_WEIGHTS) or abs(sum(weights.values()) - 1.0) > 1e-9:
        raise ValueError("weights must cover cost, lead_time and risk and sum to 1")
    if any(s.validation_status != ScenarioValidationStatus.FEASIBLE for s in scenarios):
        raise ValueError("only feasible scenarios can be compared")
    if len(scenarios) < 2:
        raise ValueError("a comparison needs at least two feasible scenarios")
    cost = _norm([s.total_cost_cents for s in scenarios])
    lead = _norm([s.lead_time_days for s in scenarios])
    risk = _norm([s.risk_score for s in scenarios])
    scored = []
    for s, c, l, r in zip(scenarios, cost, lead, risk):
        score = round(weights["cost"] * c + weights["lead_time"] * l + weights["risk"] * r, 6)
        scored.append((score, s.scenario_id, s, {"cost": round(c, 6), "lead_time": round(l, 6), "risk": round(r, 6)}))
    scored.sort(key=lambda item: (item[0], item[1]))
    cheapest = min(s.total_cost_cents for s in scenarios)
    fastest = min(s.lead_time_days for s in scenarios)
    safest = min(s.risk_score for s in scenarios)
    ranking, rationale = [], []
    for rank, (score, sid, s, parts) in enumerate(scored, start=1):
        ranking.append({"scenario_id": sid, "rank": rank, "score": score, "normalised": parts,
                        "total_cost_cents": s.total_cost_cents, "lead_time_days": s.lead_time_days,
                        "latest_delivery_date": s.latest_delivery_date, "risk_score": s.risk_score})
        notes = []
        notes.append("lowest cost" if s.total_cost_cents == cheapest
                     else f"USD {(s.total_cost_cents - cheapest) / 100:,.2f} more than the cheapest")
        notes.append("fastest delivery" if s.lead_time_days == fastest
                     else f"{s.lead_time_days - fastest} day(s) slower than the fastest")
        notes.append("lowest risk" if s.risk_score == safest else f"risk {s.risk_score} vs lowest {safest}")
        rationale.append({
            "scenario_id": sid, "rank": rank,
            "text": (f"Rank {rank}: {s.title or sid}. Total USD {s.total_cost_cents / 100:,.2f}, latest delivery "
                     f"{s.latest_delivery_date} ({s.lead_time_days} days), risk {s.risk_score}; "
                     + "; ".join(notes) + ". All four mandatory checks passed and every material action is "
                     "evidence-supported."),
            "evidence": list(s.cited_chunk_ids),
        })
    return Comparison(run_id=run_id, budget_seq=budget_seq, attempt_in_budget=attempt_in_budget,
                      ranking=tuple(ranking), rationale=tuple(rationale), weights=dict(weights),
                      created_at=created_at)
