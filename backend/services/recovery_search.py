"""Recovery Advisor, stage 1: deterministic recovery search (docs/design/recovery_advisor.md §4).

When fewer than two distinct plans pass the four checks, this works out the smallest change that would give
at least two compliant plans. It never changes the case, the workflow or any rule: every option is computed on a
**hypothetical copy** of the case context and verified with the existing calculator and checks
(``scenario_calculator.calculate``, ``constraint_service.run_checks``).

Candidate plans
* Sources are restricted exactly as scenario generation restricts them (``ScenarioGenerator.allowed_options``):
  approved suppliers with capacity whose sourcing is supported by this run's usable evidence, logistics options
  authorised by evidence for the case severity, and on-hand stock only if evidence permits it.
* Structure: all available on-hand stock (when permitted), then every combination of "supplier unused" or
  "supplier with one logistics option". Quantities are filled cheapest unit price first up to capacity;
  combinations that leave a chosen leg unused are discarded. Exhaustive over supplier and freight choices,
  representative (cheapest-first) over quantity splits.
* Distinctness: ``scenario_identity.proposal_identity``.

Options (each the minimum change that yields >= 2 distinct plans passing all four checks, other constraints fixed)
* ``spend_limit``: the cost of the second-cheapest plan that passes stock, lead time and allowlist.
* ``required_date``: the latest delivery of the second-earliest plan that passes stock, spend and allowlist.
* ``quantity``: the largest demand that two distinct plans can cover on time within the current limit.
* ``date_and_spend``: only when neither single change works; the smallest date shift (0-14 days) for which some
  spend limit gives two plans, and that limit.
* ``unapproved_supplier`` (diagnostic): plans that would pass every check except the allowlist. Always reported as
  not permitted; shown so the manager sees why the obvious fix is off-limits.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Any, Iterable

from services.case_context import CaseContext
from services.constraint_service import run_checks
from services.scenario_calculator import ActionInput, ProposalInput, ScenarioFigures, calculate
from services.scenario_identity import proposal_identity

MAX_DATE_SHIFT_DAYS = 14
OPTION_KINDS = ("spend_limit", "required_date", "quantity", "date_and_spend", "unapproved_supplier")
NOTICE_BOUND_KINDS = frozenset({"spend_limit", "required_date", "quantity", "date_and_spend"})


@dataclass(frozen=True)
class Candidate:
    proposal: ProposalInput
    figures: ScenarioFigures
    checks: dict[str, bool]

    @property
    def identity(self):
        return proposal_identity(self.proposal)

    def passes(self, *names: str) -> bool:
        return all(self.checks[n] for n in names)


ALL_CHECKS = ("stock", "lead_time", "spend_limit", "supplier_allowlist")


def hypothetical(ctx: CaseContext, **disruption_changes) -> CaseContext:
    """A copy of the case with changed disruption values (never persisted)."""
    return replace(ctx, disruption=ctx.disruption.model_copy(update=disruption_changes))


def _evaluate(proposal: ProposalInput, ctx: CaseContext) -> Candidate:
    figures = calculate(proposal, ctx)
    return Candidate(proposal, figures, {c.check.value: c.passed for c in run_checks(proposal, figures, ctx)})


def _fill(ctx: CaseContext, legs: list[tuple[str, str]], on_hand: int, demand: int,
          budget_cents: int | None = None) -> ProposalInput | None:
    """Cheapest unit price first, up to capacity (and, with ``budget_cents``, within the remaining budget after
    each leg's freight charge). None if a chosen leg would be left unused."""
    need = demand - on_hand
    item = ctx.disruption.affected_item_id
    actions: list[ActionInput] = []
    budget = None
    if budget_cents is not None:
        budget = budget_cents - sum(ctx.logistics_options[o].cost_cents for _, o in legs) \
            - 0  # on-hand stock has no purchase cost
        if budget < 0:
            return None
    for supplier_id, option_id in sorted(legs, key=lambda l: (ctx.suppliers[l[0]].unit_price_cents, l[0])):
        capacity = ctx.capacity_of(supplier_id) or 0
        quantity = min(max(need, 0), capacity)
        if budget is not None:
            quantity = min(quantity, budget // ctx.suppliers[supplier_id].unit_price_cents)
            budget -= quantity * ctx.suppliers[supplier_id].unit_price_cents
        if quantity <= 0:
            return None
        actions.append(ActionInput(supplier_id, item, quantity, option_id))
        need -= quantity
    if not actions:
        return None
    return ProposalInput(use_on_hand_units=on_hand, actions=tuple(actions))


def _leg_sets(supplier_ids: Iterable[str], option_ids: list[str]) -> Iterable[list[tuple[str, str]]]:
    pool = list(supplier_ids)
    for choice in itertools.product([None, *option_ids], repeat=len(pool)):
        legs = [(s, o) for s, o in zip(pool, choice) if o is not None]
        if legs:
            yield legs


def _distinct(candidates: Iterable[Candidate]) -> list[Candidate]:
    seen, out = set(), []
    for c in candidates:
        if c.identity not in seen:
            seen.add(c.identity)
            out.append(c)
    return out


class RecoverySearch:
    """Pure and deterministic: the same case, master data and evidence always give the same options."""

    def __init__(self, ctx: CaseContext, allowed: dict[str, Any]):
        self.ctx = ctx
        self.allowed = allowed
        d = ctx.disruption
        self.on_hand = (ctx.available_on_hand or 0) if allowed.get("on_hand_allowed") else 0
        self.suppliers = [s for s in allowed["supplier_ids"] if (ctx.capacity_of(s) or 0) > 0]
        self.options = list(allowed["logistics_option_ids"])
        self.demand = d.required_demand_units
        self.limit = d.approved_spend_limit_cents
        self.required = d.required_by_date

    # ---- candidates ----------------------------------------------------------------------------
    def candidates(self, ctx: CaseContext | None = None, *, suppliers: list[str] | None = None) -> list[Candidate]:
        ctx = ctx or self.ctx
        out = []
        demand = ctx.disruption.required_demand_units
        on_hand = min(self.on_hand, demand)
        for legs in _leg_sets(suppliers if suppliers is not None else self.suppliers, self.options):
            proposal = _fill(ctx, legs, on_hand, demand)
            if proposal is not None:
                out.append(_evaluate(proposal, ctx))
        if on_hand >= demand:  # on-hand stock alone covers the demand
            out.append(_evaluate(ProposalInput(use_on_hand_units=demand, actions=()), ctx))
        return _distinct(out)

    # ---- options ---------------------------------------------------------------------------------
    def analyse(self) -> dict[str, Any]:
        base = self.candidates()
        feasible = [c for c in base if c.passes(*ALL_CHECKS)]
        options = [self._spend(base), self._date(base), self._quantity()]
        if not options[0]["available"] and not options[1]["available"]:
            options.append(self._date_and_spend())
        options.append(self._unapproved())
        return {
            "case": {"case_id": self.ctx.disruption.case_id, "required_demand_units": self.demand,
                     "required_by_date": self.required.isoformat(), "approved_spend_limit_cents": self.limit,
                     "signal_date": self.ctx.disruption.signal_date.isoformat(),
                     "severity": self.ctx.disruption.severity.value, "available_on_hand_units": self.on_hand},
            "sources": {"supplier_ids": self.suppliers, "logistics_option_ids": self.options,
                        "on_hand_allowed": bool(self.allowed.get("on_hand_allowed")),
                        "excluded_logistics_option_ids": sorted(set(self.ctx.logistics_options) - set(self.options))},
            "candidates_evaluated": len(base),
            "currently_feasible": len(feasible),
            "options": options,
        }

    def _verified(self, ctx: CaseContext, candidates: list[Candidate]) -> list[Candidate]:
        """Re-run calculator and checks under the hypothetical case; keep plans that pass all four."""
        return [c for c in (_evaluate(c.proposal, ctx) for c in candidates) if c.passes(*ALL_CHECKS)]

    def _spend(self, base: list[Candidate]) -> dict:
        pool = sorted((c for c in base if c.passes("stock", "lead_time", "supplier_allowlist")),
                      key=lambda c: (c.figures.total_cost_cents, c.figures.latest_delivery_date))
        option = {"option_id": "OPT-SPEND", "kind": "spend_limit", "current": {"approved_spend_limit_cents": self.limit}}
        if len(pool) < 2:
            return {**option, "available": False, "required": None, "plans": [],
                    "reason": "fewer than two plans meet stock, delivery date and allowlist at any spend limit"}
        required = pool[1].figures.total_cost_cents
        plans = self._verified(hypothetical(self.ctx, approved_spend_limit_cents=required), pool[:2])
        return {**option, "available": len(plans) == 2, "plans": [self._plan(c) for c in plans],
                "required": {"approved_spend_limit_cents": required,
                             "cheapest_compliant_cost_cents": pool[0].figures.total_cost_cents,
                             "increase_cents": max(required - self.limit, 0)},
                "reason": None if len(plans) == 2 else "verification under the raised limit failed"}

    def _date(self, base: list[Candidate]) -> dict:
        pool = sorted((c for c in base if c.passes("stock", "spend_limit", "supplier_allowlist")),
                      key=lambda c: (c.figures.latest_delivery_date, c.figures.total_cost_cents))
        option = {"option_id": "OPT-DATE", "kind": "required_date",
                  "current": {"required_by_date": self.required.isoformat()}}
        if len(pool) < 2:
            return {**option, "available": False, "required": None, "plans": [],
                    "reason": "fewer than two plans meet stock, spend limit and allowlist at any delivery date"}
        new_date = max(pool[1].figures.latest_delivery_date, self.required)
        plans = self._verified(hypothetical(self.ctx, required_by_date=new_date), pool[:2])
        return {**option, "available": len(plans) == 2, "plans": [self._plan(c) for c in plans],
                "required": {"required_by_date": new_date.isoformat(), "shift_days": (new_date - self.required).days},
                "reason": None if len(plans) == 2 else "verification under the later date failed"}

    def _quantity(self) -> dict:
        """Largest demand X such that two distinct plans cover X on time within the current limit."""
        option = {"option_id": "OPT-QTY", "kind": "quantity", "current": {"required_demand_units": self.demand}}
        best: list[tuple[int, list[tuple[str, str]]]] = []
        for legs in _leg_sets(self.suppliers, self.options):
            if any(self.ctx.disruption.signal_date + timedelta(
                    days=self.ctx.suppliers[s].lead_time_days + self.ctx.logistics_options[o].transit_days)
                   > self.required for s, o in legs):
                continue
            proposal = _fill(self.ctx, legs, min(self.on_hand, self.demand), self.demand, budget_cents=self.limit)
            if proposal is not None:
                best.append((proposal.use_on_hand_units + sum(a.quantity for a in proposal.actions), legs))
        if self.on_hand:
            best.append((min(self.on_hand, self.demand), []))
        best.sort(key=lambda b: -b[0])
        max_units = best[0][0] if best else 0
        for target in sorted({u for u, _ in best}, reverse=True):
            ctx = hypothetical(self.ctx, required_demand_units=target)
            plans = []
            for units, legs in best:
                if units < target:
                    continue
                on_hand = min(self.on_hand, target)
                proposal = (ProposalInput(use_on_hand_units=target, actions=()) if not legs
                            else _fill(ctx, legs, on_hand, target))
                if proposal is not None:
                    plans.append(_evaluate(proposal, ctx))
            plans = [c for c in _distinct(plans) if c.passes(*ALL_CHECKS)]
            plans.sort(key=lambda c: (c.figures.total_cost_cents, c.figures.latest_delivery_date))
            if len(plans) >= 2 and target < self.demand:
                return {**option, "available": True, "plans": [self._plan(c) for c in plans[:2]],
                        "required": {"required_demand_units": target, "shortfall_units": self.demand - target,
                                     "coverage_percent": round(100 * target / self.demand),
                                     "max_units_single_plan": max_units},
                        "reason": None}
            if len(plans) >= 2:
                break  # the full demand is already coverable by two plans: no quantity change is needed
        return {**option, "available": False, "plans": [], "required": {"max_units_single_plan": max_units},
                "reason": "no reduced quantity gives two distinct compliant plans" if max_units < self.demand
                else "the full quantity is not the constraint"}

    def _date_and_spend(self) -> dict:
        option = {"option_id": "OPT-DATE-SPEND", "kind": "date_and_spend",
                  "current": {"required_by_date": self.required.isoformat(), "approved_spend_limit_cents": self.limit}}
        for shift in range(1, MAX_DATE_SHIFT_DAYS + 1):
            new_date = self.required + timedelta(days=shift)
            ctx = hypothetical(self.ctx, required_by_date=new_date)
            pool = sorted((c for c in self.candidates(ctx) if c.passes("stock", "lead_time", "supplier_allowlist")),
                          key=lambda c: (c.figures.total_cost_cents, c.figures.latest_delivery_date))
            if len(pool) < 2:
                continue
            limit = max(pool[1].figures.total_cost_cents, self.limit)
            plans = self._verified(hypothetical(ctx, approved_spend_limit_cents=limit), pool[:2])
            if len(plans) == 2:
                return {**option, "available": True, "plans": [self._plan(c) for c in plans],
                        "required": {"required_by_date": new_date.isoformat(), "shift_days": shift,
                                     "approved_spend_limit_cents": limit, "increase_cents": limit - self.limit},
                        "reason": None}
        return {**option, "available": False, "plans": [], "required": None,
                "reason": f"no combination of a date up to {MAX_DATE_SHIFT_DAYS} days later and a higher limit gives "
                          "two plans"}

    def _unapproved(self) -> dict:
        """Diagnostic: plans that pass every check except the supplier allowlist."""
        approved = set(self.suppliers)
        others = sorted(s for s, sup in self.ctx.suppliers.items()
                        if s not in approved and s != self.ctx.disruption.affected_supplier_id
                        and (self.ctx.capacity_of(s) or 0) > 0 and sup.allowlist_status.value != "approved")
        option = {"option_id": "OPT-UNAPPROVED", "kind": "unapproved_supplier", "current": {},
                  "suppliers": [{"supplier_id": s, "name": self.ctx.suppliers[s].name,
                                 "allowlist_status": self.ctx.suppliers[s].allowlist_status.value} for s in others]}
        if not others:
            return {**option, "available": False, "plans": [], "required": None, "count": 0,
                    "reason": "no non-approved supplier has capacity"}
        pool = [c for c in self.candidates(suppliers=sorted(approved) + others)
                if c.passes("stock", "lead_time", "spend_limit") and not c.checks["supplier_allowlist"]]
        pool.sort(key=lambda c: (c.figures.total_cost_cents, c.figures.latest_delivery_date))
        used = sorted({s for c in pool for s in c.figures.quantity_by_supplier if s in others})
        return {**option, "available": bool(pool), "count": len(pool), "plans": [self._plan(c) for c in pool[:2]],
                "required": {"suppliers_needed": used} if pool else None,
                "reason": None if pool else "no plan would pass even with a non-approved supplier"}

    # ---- presentation ----------------------------------------------------------------------------
    def _plan(self, c: Candidate) -> dict:
        f = c.figures
        return {
            "use_on_hand_units": c.proposal.use_on_hand_units,
            "actions": [{"supplier_id": a.supplier_id, "supplier_name": self.ctx.suppliers[a.supplier_id].name,
                         "allowlist_status": self.ctx.suppliers[a.supplier_id].allowlist_status.value,
                         "quantity": a.quantity, "logistics_option_id": a.logistics_option_id,
                         "mode": self.ctx.logistics_options[a.logistics_option_id].mode.value,
                         "delivery_date": None if fig.delivery_date is None else fig.delivery_date.isoformat()}
                        for a, fig in zip(c.proposal.actions, f.actions)],
            "supply_units": f.requested_supply_units,
            "total_cost_cents": f.total_cost_cents,
            "latest_delivery_date": None if f.latest_delivery_date is None else f.latest_delivery_date.isoformat(),
            "risk_score": f.risk_score,
            "checks": dict(c.checks),
        }


def analyse(ctx: CaseContext, allowed: dict[str, Any]) -> dict[str, Any]:
    return RecoverySearch(ctx, allowed).analyse()
