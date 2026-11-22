from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from models.signal import DisruptionSignal

VALID = {
    "schema_version": "1.0",
    "case_id": "DEMO-001",
    "disruption_type": "port_closure",
    "affected_supplier_id": "S1",
    "affected_item_id": "ITEM-A",
    "affected_supplier_remaining_capacity": 0,
    "severity": "high",
    "signal_date": "2026-12-01",
    "required_by_date": "2026-12-15",
    "required_demand_units": 1000,
    "approved_spend_limit": "50000.00",
}


def test_valid_signal_and_conversion():
    s = DisruptionSignal.model_validate(VALID)
    assert s.approved_spend_limit_cents == 5_000_000
    d = s.to_disruption(run_id="1b4e28ba-2fa1-41d2-883f-0016d3cca427", source_filename="DEMO-001.json",
                        source_sha256="a" * 64, received_at=datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert d.affected_supplier_remaining_capacity == 0  # zero remaining capacity is valid (A18)
    assert d.required_demand_units == 1000


def test_remaining_capacity_defaults_to_zero():
    data = dict(VALID)
    data.pop("affected_supplier_remaining_capacity")
    assert DisruptionSignal.model_validate(data).affected_supplier_remaining_capacity == 0


def test_integer_spend_limit_accepted():
    assert DisruptionSignal.model_validate(dict(VALID, approved_spend_limit=50000)).approved_spend_limit_cents == 5_000_000


@pytest.mark.parametrize(
    "change",
    [
        {"unexpected": "field"},
        {"schema_version": "2.0"},
        {"case_id": "has space"},
        {"severity": "apocalyptic"},
        {"signal_date": "01/12/2026"},
        {"required_by_date": "2026-11-30"},  # before signal date
        {"required_demand_units": 0},
        {"required_demand_units": "1000"},  # strict int
        {"required_demand_units": 10.5},
        {"approved_spend_limit": 0},
        {"approved_spend_limit": "-1"},
        {"approved_spend_limit": 50000.0},  # floats not allowed for money
        {"approved_spend_limit": "50000.001"},  # more than 2 decimals
        {"affected_supplier_remaining_capacity": -1},
        {"disruption_type": "x"},
        {"description": "x" * 1001},
    ],
)
def test_invalid_signals_rejected(change):
    with pytest.raises(ValidationError):
        DisruptionSignal.model_validate({**VALID, **change})


@pytest.mark.parametrize("missing", ["case_id", "affected_supplier_id", "signal_date", "required_demand_units",
                                     "approved_spend_limit", "severity"])
def test_missing_required_field_rejected(missing):
    data = dict(VALID)
    data.pop(missing)
    with pytest.raises(ValidationError):
        DisruptionSignal.model_validate(data)
