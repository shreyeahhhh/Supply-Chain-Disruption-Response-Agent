"""The four mandatory deterministic checks (BRD §5.1, §5.2 Constraint Validation; plan §8.3).

Each check has a defined input, threshold and pass/fail rule and returns its observed value,
threshold and violations. Any missing or inconsistent input fails the check (fail closed).
Violation codes match data/cases/expected_outcomes.json exactly:

* stock:              ON_HAND_EXCEEDS_AVAILABLE:{u}>{H}, ITEM_MISMATCH:action{i}, CAPACITY_EXCEEDED:{supplier},
                      SHORTFALL:{requested}<{demand}, MISSING_DATA:{field}
* lead_time:          LATE_DELIVERY:action{i}:{delivery}>{required_by}, MISSING_DATA:{field}
* spend_limit:        OVER_LIMIT:{total_cents}>{limit_cents}, MISSING_DATA:{field}
* supplier_allowlist: NOT_ALLOWLISTED:{supplier}, MISSING_DATA:{field}
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from models.domain import ConstraintResult
from models.enums import AllowlistStatus, CheckName
from services.case_context import CaseContext
from services.scenario_calculator import ProposalInput, ScenarioFigures


@dataclass(frozen=True)
class CheckOutcome:
    check: CheckName
    passed: bool
    observed: str
    threshold: str
    violations: tuple[str, ...]
    detail: dict[str, Any] = field(default_factory=dict)

    def to_model(self, scenario_id: str, evaluated_at: datetime) -> ConstraintResult:
        return ConstraintResult(scenario_id=scenario_id, check_name=self.check, passed=self.passed,
                                observed=self.observed, threshold=self.threshold,
                                violation=None if self.passed else "; ".join(self.violations),
                                detail={**self.detail, "violations": list(self.violations)},
                                evaluated_at=evaluated_at)


def _outcome(check, observed, threshold, violations, detail) -> CheckOutcome:
    return CheckOutcome(check, not violations, str(observed), str(threshold), tuple(violations), detail)


def check_stock(proposal: ProposalInput, figures: ScenarioFigures, ctx: CaseContext) -> CheckOutcome:
    demand = ctx.disruption.required_demand_units
    available = ctx.available_on_hand
    violations: list[str] = []
    if available is None:
        violations.append(f"MISSING_DATA:inventory_item:{ctx.disruption.affected_item_id}")
    elif proposal.use_on_hand_units > available:
        violations.append(f"ON_HAND_EXCEEDS_AVAILABLE:{proposal.use_on_hand_units}>{available}")
    for idx, action in enumerate(proposal.actions):
        if action.item_id != ctx.disruption.affected_item_id:
            violations.append(f"ITEM_MISMATCH:action{idx}")
    capacity_table = []
    for supplier_id, qty in figures.quantity_by_supplier.items():
        capacity = ctx.capacity_of(supplier_id)
        ok = capacity is not None and qty <= capacity
        capacity_table.append({"supplier_id": supplier_id, "requested": qty, "capacity": capacity, "passed": ok})
        if capacity is None:
            violations.append(f"MISSING_DATA:supplier:{supplier_id}")
        elif qty > capacity:
            violations.append(f"CAPACITY_EXCEEDED:{supplier_id}")
    if figures.requested_supply_units < demand:
        violations.append(f"SHORTFALL:{figures.requested_supply_units}<{demand}")
    return _outcome(CheckName.STOCK, figures.requested_supply_units, demand, violations, {
        "requested_supply_units": figures.requested_supply_units, "use_on_hand_units": proposal.use_on_hand_units,
        "available_on_hand_units": available, "capacity_by_supplier": capacity_table})


def check_lead_time(proposal: ProposalInput, figures: ScenarioFigures, ctx: CaseContext) -> CheckOutcome:
    required = ctx.disruption.required_by_date
    violations: list[str] = []
    per_action = []
    for action, fig in zip(proposal.actions, figures.actions):
        if fig.delivery_date is None:
            violations.append(f"MISSING_DATA:action{fig.action_idx}:"
                              f"{'supplier' if action.supplier_id not in ctx.suppliers else 'logistics_option'}")
        elif fig.delivery_date > required:
            violations.append(f"LATE_DELIVERY:action{fig.action_idx}:{fig.delivery_date.isoformat()}>{required.isoformat()}")
        per_action.append({"action_idx": fig.action_idx,
                           "delivery_date": None if fig.delivery_date is None else fig.delivery_date.isoformat()})
    observed = "n/a" if figures.latest_delivery_date is None else figures.latest_delivery_date.isoformat()
    if not proposal.actions:
        observed = ctx.disruption.signal_date.isoformat()  # on-hand only: available on the signal date
    return _outcome(CheckName.LEAD_TIME, observed, required.isoformat(), violations, {"deliveries": per_action})


def check_spend_limit(proposal: ProposalInput, figures: ScenarioFigures, ctx: CaseContext) -> CheckOutcome:
    limit = ctx.disruption.approved_spend_limit_cents
    violations: list[str] = []
    if figures.total_cost_cents is None:
        violations.extend(f"MISSING_DATA:{m}" for m in figures.missing)
        if not figures.missing:
            violations.append("MISSING_DATA:cost")
    elif figures.total_cost_cents > limit:
        violations.append(f"OVER_LIMIT:{figures.total_cost_cents}>{limit}")
    return _outcome(CheckName.SPEND_LIMIT, "n/a" if figures.total_cost_cents is None else figures.total_cost_cents,
                    limit, violations, {"purchase_cost_cents": figures.purchase_cost_cents,
                                        "logistics_cost_cents": figures.logistics_cost_cents,
                                        "shipment_legs": [f"{s}/{o}" for s, o in figures.shipment_legs]})


def check_supplier_allowlist(proposal: ProposalInput, figures: ScenarioFigures, ctx: CaseContext) -> CheckOutcome:
    violations: list[str] = []
    statuses = {}
    for supplier_id in figures.quantity_by_supplier:
        supplier = ctx.suppliers.get(supplier_id)
        if supplier is None:
            violations.append(f"MISSING_DATA:supplier:{supplier_id}")
            statuses[supplier_id] = None
        else:
            statuses[supplier_id] = supplier.allowlist_status.value
            if supplier.allowlist_status != AllowlistStatus.APPROVED:
                violations.append(f"NOT_ALLOWLISTED:{supplier_id}")
    observed = ",".join(f"{s}:{v}" for s, v in statuses.items()) or "no suppliers"
    return _outcome(CheckName.SUPPLIER_ALLOWLIST, observed, "approved", violations, {"statuses": statuses})


def run_checks(proposal: ProposalInput, figures: ScenarioFigures, ctx: CaseContext) -> list[CheckOutcome]:
    """All four mandatory checks, always all four, in a fixed order."""
    return [check_stock(proposal, figures, ctx), check_lead_time(proposal, figures, ctx),
            check_spend_limit(proposal, figures, ctx), check_supplier_allowlist(proposal, figures, ctx)]
