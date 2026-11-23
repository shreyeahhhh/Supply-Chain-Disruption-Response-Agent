"""Frontend addition A4: optional case fields and offset on GET /runs (read-only, copied from stored records)."""

from __future__ import annotations

import json

from tests.support.graph import CASES, case_entry

OLD_FIELDS = {"run_id", "case_id", "status", "current_node", "submitted_by", "created_at", "updated_at"}
CASE_FIELDS = {"severity", "disruption_type", "affected_supplier_id", "affected_supplier_name", "affected_item_id",
               "affected_item_description", "signal_date", "required_by_date", "required_demand_units"}


def test_run_summaries_carry_case_fields_from_the_stored_signal(api_factory):
    api = api_factory("DEMO-001")
    run_id = api.submit("DEMO-001").json()["run_id"]
    row = next(r for r in api.get("/runs").json() if r["run_id"] == run_id)
    signal = json.loads((CASES / case_entry("DEMO-001")["signal_file"]).read_text(encoding="utf-8"))
    assert set(row) == OLD_FIELDS | CASE_FIELDS
    assert row["case_id"] == "DEMO-001" and row["status"] == "awaiting_approval"
    for field in ("severity", "disruption_type", "affected_supplier_id", "affected_item_id", "signal_date",
                  "required_by_date", "required_demand_units"):
        assert row[field] == signal[field]
    assert row["affected_supplier_name"].startswith("Aurora") and row["affected_item_description"]
    detail = api.get(f"/runs/{run_id}").json()
    assert detail["severity"] == "high" and detail["required_by_date"] == signal["required_by_date"]


def test_runs_rejected_at_intake_have_null_case_fields(api):
    run_id = api.submit("DEMO-001", filename="bad.txt").json()["run_id"]
    row = next(r for r in api.get("/runs").json() if r["run_id"] == run_id)
    assert row["status"] == "failed" and row["case_id"] is None
    assert all(row[f] is None for f in CASE_FIELDS)


def test_offset_pages_without_overlap(api):
    ids = {api.submit("DEMO-001", filename="bad.txt").json()["run_id"] for _ in range(5)}
    first = [r["run_id"] for r in api.get("/runs", params={"limit": 2}).json()]
    second = [r["run_id"] for r in api.get("/runs", params={"limit": 2, "offset": 2}).json()]
    third = [r["run_id"] for r in api.get("/runs", params={"limit": 2, "offset": 4}).json()]
    assert len(first) == 2 and len(second) == 2 and len(third) == 1
    assert set(first) | set(second) | set(third) == ids and not set(first) & set(second)
    assert api.get("/runs", params={"offset": 801}).status_code == 422
    assert api.get("/runs", params={"offset": -1}).status_code == 422
