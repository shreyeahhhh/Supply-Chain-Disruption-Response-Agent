"""Deterministic scenario figures (plan §8.2). The LLM supplies only IDs, quantities and
evidence references; every number here is computed from case data.

* Quantities are aggregated per supplier before any capacity comparison.
* A shipment leg is one (supplier, logistics option) pair; its freight cost is charged once.
* Each action's delivery date = signal date + supplier lead time + transit time (calendar days).
* Requested supply = on-hand use + full proposed quantities (never capped).
* Risk (1-5) = quantity-weighted mean of (supplier risk + option risk) / 2; on-hand stock has no supply risk.
* Missing records never raise: the affected figures are None and the reason is recorded, so the
  dependent checks fail closed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from services.case_context import CaseContext


@dataclass(frozen=True)
class ActionInput:
    supplier_id: str
    item_id: str
    quantity: int
    logistics_option_id: str
    evidence_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class ClaimInput:
    text: str
    evidence_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProposalInput:
    """One proposed scenario, as validated LLM output (T7) or a golden fixture."""

    use_on_hand_units: int
    actions: tuple[ActionInput, ...]
    on_hand_evidence_refs: tuple[str, ...] = ()
    title: str = ""
    assumptions: tuple[ClaimInput, ...] = ()
    trade_offs: tuple[ClaimInput, ...] = ()
    risk_narrative: str = ""

    @classmethod
    def from_wire(cls, scenario) -> "ProposalInput":
        """Adapter for ``models.llm_schemas.WireScenario``."""
        return cls(
            use_on_hand_units=scenario.use_on_hand_units,
            actions=tuple(ActionInput(a.supplier_id, a.item_id, a.quantity, a.logistics_option_id,
                                      tuple(a.evidence_refs)) for a in scenario.actions),
            on_hand_evidence_refs=tuple(scenario.on_hand_evidence_refs),
            title=scenario.title,
            assumptions=tuple(ClaimInput(c.text, tuple(c.evidence_refs)) for c in scenario.assumptions),
            trade_offs=tuple(ClaimInput(c.text, tuple(c.evidence_refs)) for c in scenario.trade_offs),
            risk_narrative=scenario.risk_narrative,
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ProposalInput":
        """Adapter for golden proposals in data/cases/expected_outcomes.json (refs optional)."""
        return cls(
            use_on_hand_units=int(data["use_on_hand_units"]),
            actions=tuple(ActionInput(a["supplier_id"], a["item_id"], int(a["quantity"]), a["logistics_option_id"],
                                      tuple(a.get("evidence_refs", ()))) for a in data["actions"]),
            on_hand_evidence_refs=tuple(data.get("on_hand_evidence_refs", ())),
            title=data.get("title", ""),
        )


@dataclass(frozen=True)
class ActionFigures:
    action_idx: int
    delivery_date: date | None
    lead_days: int | None
    line_purchase_cost_cents: int | None


@dataclass(frozen=True)
class ScenarioFigures:
    quantity_by_supplier: dict[str, int]
    requested_supply_units: int
    actions: tuple[ActionFigures, ...]
    shipment_legs: tuple[tuple[str, str], ...]
    purchase_cost_cents: int | None
    logistics_cost_cents: int | None
    total_cost_cents: int | None
    lead_time_days: int | None
    latest_delivery_date: date | None
    risk_score: float | None
    missing: tuple[str, ...] = field(default_factory=tuple)

    def breakdown(self) -> dict[str, Any]:
        return {
            "quantity_by_supplier": dict(self.quantity_by_supplier),
            "requested_supply_units": self.requested_supply_units,
            "shipment_legs": [f"{s}/{o}" for s, o in self.shipment_legs],
            "purchase_cost_cents": self.purchase_cost_cents,
            "logistics_cost_cents": self.logistics_cost_cents,
            "total_cost_cents": self.total_cost_cents,
            "delivery_dates": [None if a.delivery_date is None else a.delivery_date.isoformat() for a in self.actions],
            "missing_data": list(self.missing),
        }


def calculate(proposal: ProposalInput, ctx: CaseContext) -> ScenarioFigures:
    missing: list[str] = []
    quantity: dict[str, int] = {}
    for action in proposal.actions:
        quantity[action.supplier_id] = quantity.get(action.supplier_id, 0) + action.quantity

    signal = ctx.disruption.signal_date
    action_figures: list[ActionFigures] = []
    for idx, action in enumerate(proposal.actions):
        supplier = ctx.suppliers.get(action.supplier_id)
        option = ctx.logistics_options.get(action.logistics_option_id)
        if supplier is None:
            missing.append(f"supplier:{action.supplier_id}")
        if option is None:
            missing.append(f"logistics_option:{action.logistics_option_id}")
        lead = None if supplier is None or option is None else supplier.lead_time_days + option.transit_days
        action_figures.append(ActionFigures(
            action_idx=idx,
            delivery_date=None if lead is None else signal + timedelta(days=lead),
            lead_days=lead,
            line_purchase_cost_cents=None if supplier is None else action.quantity * supplier.unit_price_cents,
        ))

    legs = tuple(dict.fromkeys((a.supplier_id, a.logistics_option_id) for a in proposal.actions))
    purchase = None
    if all(s in ctx.suppliers for s in quantity):
        purchase = sum(q * ctx.suppliers[s].unit_price_cents for s, q in quantity.items())
    logistics = None
    if all(o in ctx.logistics_options for _, o in legs):
        logistics = sum(ctx.logistics_options[o].cost_cents for _, o in legs)
    total = None if purchase is None or logistics is None else purchase + logistics

    leads = [a.lead_days for a in action_figures]
    if not leads:
        lead_time = 0  # on-hand only: available on the signal date
    else:
        lead_time = None if any(x is None for x in leads) else max(leads)
    latest = None if lead_time is None else signal + timedelta(days=lead_time)

    risk = None
    total_qty = sum(a.quantity for a in proposal.actions)
    if total_qty == 0:
        risk = 1.0
    elif all(a.supplier_id in ctx.suppliers and a.logistics_option_id in ctx.logistics_options
             for a in proposal.actions):
        weighted = sum(a.quantity * (ctx.suppliers[a.supplier_id].risk_rating
                                     + ctx.logistics_options[a.logistics_option_id].risk_rating) / 2
                       for a in proposal.actions)
        risk = round(weighted / total_qty, 4)

    return ScenarioFigures(
        quantity_by_supplier=quantity,
        requested_supply_units=proposal.use_on_hand_units + sum(quantity.values()),
        actions=tuple(action_figures),
        shipment_legs=legs,
        purchase_cost_cents=purchase,
        logistics_cost_cents=logistics,
        total_cost_cents=total,
        lead_time_days=lead_time,
        latest_delivery_date=latest,
        risk_score=risk,
        missing=tuple(dict.fromkeys(missing)),
    )
