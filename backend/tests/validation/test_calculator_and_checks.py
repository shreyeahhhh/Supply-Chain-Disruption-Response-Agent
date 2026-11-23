"""Deterministic figures and the four mandatory checks, including the plan §8.5 edge cases."""

from __future__ import annotations

from datetime import date

import pytest

from models.enums import CheckName
from services.case_context import CaseContext
from services.constraint_service import run_checks
from services.scenario_calculator import calculate
from tests.validation.conftest import MASTER, context, proposal

B, C, D, E, A = "SUP-BRIGHTON", "SUP-CALDERA", "SUP-DUNMORE", "SUP-EASTLAKE", "SUP-AURORA"
AIR, SEA, ROAD = "LOG-AIR-01", "LOG-SEA-01", "LOG-ROAD-01"


def results(p, ctx):
    figures = calculate(p, ctx)
    return figures, {c.check.value: c for c in run_checks(p, figures, ctx)}


def failing(checks):
    return {k for k, c in checks.items() if not c.passed}


# ---- figures ---------------------------------------------------------------------------------
def test_g1_figures():
    f, _ = results(proposal((B, 600, ROAD), (C, 200, ROAD)), context())
    assert f.quantity_by_supplier == {B: 600, C: 200} and f.requested_supply_units == 1000
    assert [a.delivery_date for a in f.actions] == [date(2026, 12, 10), date(2026, 12, 12)]
    assert (f.purchase_cost_cents, f.logistics_cost_cents, f.total_cost_cents) == (3_300_000, 500_000, 3_800_000)
    assert (f.lead_time_days, f.latest_delivery_date, f.risk_score) == (11, date(2026, 12, 12), 2.0)


def test_split_actions_share_one_leg_e2():
    f, checks = results(proposal((B, 300, ROAD), (B, 300, ROAD), (C, 200, ROAD)), context())
    assert f.shipment_legs == ((B, ROAD), (C, ROAD)) and f.total_cost_cents == 3_800_000
    assert not failing(checks)


def test_multiple_legs_e9():
    f, checks = results(proposal((B, 600, AIR), (C, 200, ROAD)), context())
    assert f.logistics_cost_cents == 850_000 and f.total_cost_cents == 4_150_000
    assert f.risk_score == 1.625 and not failing(checks)


def test_on_hand_only_scenario():
    ctx = context(required_demand_units=150)
    f, checks = results(proposal(u=150), ctx)
    assert (f.total_cost_cents, f.lead_time_days, f.latest_delivery_date) == (0, 0, date(2026, 12, 1))
    assert f.risk_score == 1.0 and not failing(checks)


# ---- isolated failures (each check alone) -------------------------------------------------------
def test_stock_shortfall_only():
    _, checks = results(proposal((B, 500, ROAD)), context())
    assert failing(checks) == {"stock"} and checks["stock"].violations == ("SHORTFALL:700<1000",)


def test_capacity_aggregated_per_supplier_e1():
    _, checks = results(proposal((B, 400, ROAD), (B, 400, AIR)), context())
    assert failing(checks) == {"stock"}
    assert checks["stock"].violations == ("CAPACITY_EXCEEDED:SUP-BRIGHTON",)
    assert checks["stock"].observed == "1000"  # requested supply, not capped
    table = checks["stock"].detail["capacity_by_supplier"]
    assert table == [{"supplier_id": B, "requested": 800, "capacity": 600, "passed": False}]


def test_affected_supplier_uses_signal_remaining_capacity_e7():
    _, checks = results(proposal((A, 400, ROAD), (B, 400, ROAD)), context())
    assert failing(checks) == {"stock"} and checks["stock"].violations == ("CAPACITY_EXCEEDED:SUP-AURORA",)
    _, ok = results(proposal((A, 400, ROAD), (B, 400, ROAD)), context(affected_supplier_remaining_capacity=400))
    assert not failing(ok)


def test_on_hand_over_allocation_e6():
    _, checks = results(proposal((B, 600, ROAD), (C, 200, ROAD), u=250), context())
    assert failing(checks) == {"stock"} and checks["stock"].violations == ("ON_HAND_EXCEEDS_AVAILABLE:250>200",)


def test_item_mismatch_fails_stock():
    p = proposal((B, 600, ROAD), (C, 200, ROAD))
    from dataclasses import replace

    p = replace(p, actions=(replace(p.actions[0], item_id="ITEM-OTHER"), p.actions[1]))
    _, checks = results(p, context())
    assert "ITEM_MISMATCH:action0" in checks["stock"].violations


def test_lead_time_only():
    _, checks = results(proposal((B, 600, AIR), (C, 200, AIR)), context("DEMO-003"))
    assert failing(checks) == {"lead_time"}
    assert checks["lead_time"].violations == ("LATE_DELIVERY:action1:2026-12-10>2026-12-08",)


def test_spend_only():
    _, checks = results(proposal((B, 600, ROAD), (C, 200, ROAD)), context("DEMO-004"))
    assert failing(checks) == {"spend_limit"} and checks["spend_limit"].violations == ("OVER_LIMIT:3800000>3000000",)


@pytest.mark.parametrize(("supplier", "status"), [(E, "suspended"), (D, "not_approved")])
def test_allowlist_only(supplier, status):
    ctx = context("DEMO-005")
    _, checks = results(proposal((supplier, 600, ROAD if supplier == D else AIR)), ctx)
    assert failing(checks) == {"supplier_allowlist"}
    assert checks["supplier_allowlist"].violations == (f"NOT_ALLOWLISTED:{supplier}",)
    assert checks["supplier_allowlist"].detail["statuses"][supplier] == status


# ---- boundaries -----------------------------------------------------------------------------------
@pytest.mark.parametrize(("required_by", "ok"), [(date(2026, 12, 12), True), (date(2026, 12, 11), False)])
def test_delivery_boundary_e3(required_by, ok):
    _, checks = results(proposal((B, 600, ROAD), (C, 200, ROAD)), context(required_by_date=required_by))
    assert checks["lead_time"].passed is ok


@pytest.mark.parametrize(("limit", "ok"), [(3_800_000, True), (3_799_999, False)])
def test_spend_boundary_e4(limit, ok):
    _, checks = results(proposal((B, 600, ROAD), (C, 200, ROAD)), context(approved_spend_limit_cents=limit))
    assert checks["spend_limit"].passed is ok


@pytest.mark.parametrize(("u", "ok"), [(200, True), (199, False)])
def test_stock_boundary_e5(u, ok):
    _, checks = results(proposal((B, 600, ROAD), (C, 200, ROAD), u=u), context())
    assert checks["stock"].passed is ok


# ---- combined failures and fail-closed ---------------------------------------------------------------
def test_all_four_checks_fail_together():
    # EASTLAKE 900 by sea in DEMO-004: 900 > 800 capacity, 4+12 days late, USD 35,700 > 30,000, suspended
    _, checks = results(proposal((E, 900, SEA)), context("DEMO-004"))
    assert failing(checks) == set(CheckName)
    assert checks["stock"].violations == ("CAPACITY_EXCEEDED:SUP-EASTLAKE",)
    assert checks["lead_time"].violations == ("LATE_DELIVERY:action0:2026-12-17>2026-12-15",)
    assert checks["spend_limit"].violations == ("OVER_LIMIT:3570000>3000000",)


def test_two_checks_fail_together_g3_demo001_style():
    _, checks = results(proposal((D, 800, SEA)), context())  # late (15 days) and not allowlisted
    assert failing(checks) == {"lead_time", "supplier_allowlist"}


def test_missing_supplier_record_fails_closed_e8b():
    ctx = context()
    reduced = CaseContext(ctx.disruption, ctx.item, {k: v for k, v in ctx.suppliers.items() if k != C},
                          ctx.logistics_options)
    f, checks = results(proposal((B, 600, ROAD), (C, 200, ROAD)), reduced)
    assert f.total_cost_cents is None and f.risk_score is None and "supplier:SUP-CALDERA" in f.missing
    assert failing(checks) == set(CheckName)
    assert "MISSING_DATA:supplier:SUP-CALDERA" in checks["spend_limit"].violations
    assert "MISSING_DATA:supplier:SUP-CALDERA" in checks["supplier_allowlist"].violations


def test_unknown_logistics_option_fails_closed():
    _, checks = results(proposal((B, 600, "LOG-RAIL-99"), (C, 200, ROAD)), context())
    assert {"lead_time", "spend_limit"} <= failing(checks)
    assert "MISSING_DATA:logistics_option:LOG-RAIL-99" in checks["spend_limit"].violations


def test_missing_inventory_record_fails_stock():
    ctx = context()
    _, checks = results(proposal((B, 600, ROAD), (C, 200, ROAD)), CaseContext(ctx.disruption, None, ctx.suppliers,
                                                                             ctx.logistics_options))
    assert "MISSING_DATA:inventory_item:ITEM-VALVE-200" in checks["stock"].violations


def test_checks_always_run_all_four_in_fixed_order():
    figures = calculate(proposal((B, 600, ROAD)), context())
    assert [c.check for c in run_checks(proposal((B, 600, ROAD)), figures, context())] == list(CheckName)


def test_failed_outcome_maps_to_constraint_result_model():
    from tests.validation.conftest import NOW

    _, checks = results(proposal((B, 500, ROAD)), context())
    model = checks["stock"].to_model("sid", NOW)
    assert model.passed is False and model.violation == "SHORTFALL:700<1000"
    assert model.detail["violations"] == ["SHORTFALL:700<1000"]
    assert MASTER  # master data loaded
