"""Frontend additions A3 (/reference), A5 (supplier_context) and A6 (/knowledge/chunks/{id}): read-only."""

from __future__ import annotations

import sqlite3

import pytest

from tests.support.knowledge import load_master


def counts(api) -> dict:
    conn = sqlite3.connect(api.app.state.settings.app_db_path)
    try:
        names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return {n: conn.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names}
    finally:
        conn.close()


@pytest.mark.parametrize("who", ["business", "manager", "expert", "admin", "compliance"])
def test_reference_returns_stored_master_data(api, who):
    before = counts(api)
    body = api.get("/reference", who=who).json()
    master = load_master()
    assert {s["supplier_id"] for s in body["suppliers"]} == {s.supplier_id for s in master["suppliers"]}
    brighton = next(s for s in body["suppliers"] if s["supplier_id"] == "SUP-BRIGHTON")
    assert brighton == next(s for s in master["suppliers"] if s.supplier_id == "SUP-BRIGHTON").model_dump(mode="json")
    assert [i["item_id"] for i in body["inventory_items"]] == ["ITEM-VALVE-200"]
    assert {o["mode"] for o in body["logistics_options"]} == {"air", "sea", "road"}
    assert counts(api) == before


def test_run_detail_exposes_the_stored_supplier_context(api):
    run_id = api.submit("DEMO-001").json()["run_id"]
    ctx = api.get(f"/runs/{run_id}").json()["supplier_context"]
    assert ctx["affected_supplier_id"] == "SUP-AURORA" and ctx["available_on_hand"] == 200
    assert ctx["suppliers"]["SUP-AURORA"]["case_capacity"] == 0  # remaining capacity from the signal (A14)
    assert ctx == api.app.state.runner.snapshot(run_id).values["supplier_context"]


def test_supplier_context_is_null_for_an_intake_rejection(api):
    run_id = api.submit("DEMO-001", filename="bad.txt").json()["run_id"]
    assert api.get(f"/runs/{run_id}").json()["supplier_context"] is None


def test_chunk_detail_returns_the_indexed_passage_and_validity(api):
    run_id = api.submit("DEMO-001").json()["run_id"]
    detail = api.get(f"/runs/{run_id}").json()
    chunk_id = next(i["chunk_id"] for i in detail["evidence"]["items"] if ":SOP-DISR-001:" in i["chunk_id"])
    before = counts(api)
    body = api.get(f"/knowledge/chunks/{chunk_id}", params={"as_of": "2026-12-01"}).json()
    stored = api.repos.knowledge.get_chunks([chunk_id])[chunk_id]
    assert body["text"] == stored.text and body["page"] == stored.page and body["section_id"] == stored.section_id
    assert body["doc_id"] == "SOP-DISR-001" and body["version"] == 1 and body["doc_name"]
    assert body["section_heading"] and body["validity"] == "usable" and body["in_active_index"] is True
    stale = api.get(f"/knowledge/chunks/{chunk_id}", params={"as_of": "2027-04-05"}).json()
    assert stale["validity"] == "stale_review_expired"
    assert counts(api) == before


def test_unknown_chunk_is_404(api):
    resp = api.get("/knowledge/chunks/IB-x:NOPE:v1:s1:c0")
    assert resp.status_code == 404 and resp.json()["error_code"] == "not_found"
