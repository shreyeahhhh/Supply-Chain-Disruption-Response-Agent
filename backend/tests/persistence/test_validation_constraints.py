"""DB-enforced validation rules: feasibility, immutability of validation results,
approved-only evidence, top-3 ranks, and manifest tag rules."""

from __future__ import annotations

import sqlite3

import pytest

from models.enums import CheckName, DocType, EvidenceTag, ScenarioValidationStatus

DB_ERR = (sqlite3.IntegrityError, sqlite3.DatabaseError)


def insert(conn, table, row, on_conflict=None):
    cols = ", ".join(row)
    params = ", ".join(f":{c}" for c in row)
    suffix = " ON CONFLICT DO NOTHING" if on_conflict == "nothing" else ""
    conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({params}){suffix}", row)


@pytest.fixture()
def pending(b):
    run_id = b.new_run()
    budget, attempt = b.start_attempt(run_id)
    return run_id, b.add_scenario(run_id, budget, attempt, 0)


# ---- feasibility ------------------------------------------------------------------------
@pytest.mark.parametrize("failing", [(c,) for c in CheckName])
def test_any_failed_check_blocks_feasible(b, pending, failing):
    _, sid = pending
    b.record_checks(sid, failing=failing)
    with pytest.raises(DB_ERR, match="feasible requires"):
        b.validate(sid, ScenarioValidationStatus.FEASIBLE)
    b.validate(sid, ScenarioValidationStatus.INFEASIBLE)


def test_unsupported_evidence_blocks_feasible_even_if_checks_pass(b, pending):
    _, sid = pending
    b.record_checks(sid, evidence_ok=False)
    with pytest.raises(DB_ERR):
        b.validate(sid, ScenarioValidationStatus.FEASIBLE, evidence_supported=True)
    with pytest.raises(DB_ERR):
        b.validate(sid, ScenarioValidationStatus.FEASIBLE, evidence_supported=False)  # CHECK
    b.validate(sid, ScenarioValidationStatus.INFEASIBLE, evidence_supported=False)


def test_validation_requires_all_four_checks_recorded(b, pending):
    run_id, sid = pending
    insert(b.conn, "constraint_results", {
        "scenario_id": sid, "check_name": "stock", "passed": 1, "observed": "1000", "threshold": "1000",
        "violation": None, "detail_json": "{}", "evaluated_at": "2026-12-01T09:00:00+00:00"})
    with pytest.raises(DB_ERR, match="all four"):
        b.validate(sid, ScenarioValidationStatus.INFEASIBLE)


def test_fully_passing_supported_scenario_cannot_be_marked_infeasible(b, pending):
    _, sid = pending
    b.record_checks(sid)
    with pytest.raises(DB_ERR, match="cannot be marked infeasible"):
        b.validate(sid, ScenarioValidationStatus.INFEASIBLE)


def test_validated_scenario_and_results_are_immutable(b, pending):
    _, sid = pending
    b.record_checks(sid)
    b.validate(sid, ScenarioValidationStatus.FEASIBLE)
    with pytest.raises(DB_ERR, match="immutable"):
        b.conn.execute("UPDATE response_scenarios SET validation_status = 'pending', evidence_supported = NULL, "
                       "validated_at = NULL WHERE scenario_id = ?", (sid,))
    with pytest.raises(DB_ERR, match="immutable"):
        b.conn.execute("UPDATE constraint_results SET passed = 0, violation = 'x' WHERE scenario_id = ?", (sid,))
    with pytest.raises(DB_ERR, match="pending"):
        insert(b.conn, "evidence_checks", {
            "scenario_id": sid, "claim_ref": "action:1", "required_tag": "standard_freight", "passed": 1,
            "supporting_chunk_ids_json": '["c"]', "failure_reason": None})


def test_scenario_figures_cannot_change_during_validation(b, pending):
    _, sid = pending
    with pytest.raises(DB_ERR, match="only the validation outcome"):
        b.conn.execute("UPDATE response_scenarios SET total_cost_cents = 1 WHERE scenario_id = ?", (sid,))


def test_scenarios_inserted_as_pending_only(b):
    run_id = b.new_run()
    budget, attempt = b.start_attempt(run_id)
    sid = f"{run_id}:b{budget}:a{attempt}:s0"
    with pytest.raises(DB_ERR):
        insert(b.conn, "response_scenarios", {
            "scenario_id": sid, "run_id": run_id, "budget_seq": budget, "attempt_in_budget": attempt, "idx": 0,
            "title": "t", "use_on_hand_units": 0, "cost_breakdown_json": "{}", "assumptions_json": "[]",
            "trade_offs_json": "[]", "evidence_supported": 1, "validation_status": "feasible",
            "created_at": "2026-12-01T09:00:00+00:00", "validated_at": "2026-12-01T09:00:00+00:00"})


def test_scenario_id_must_be_the_stable_derived_id(b):
    run_id = b.new_run()
    budget, attempt = b.start_attempt(run_id)
    with pytest.raises(DB_ERR):
        insert(b.conn, "response_scenarios", {
            "scenario_id": "random-id", "run_id": run_id, "budget_seq": budget, "attempt_in_budget": attempt,
            "idx": 0, "title": "t", "use_on_hand_units": 0, "cost_breakdown_json": "{}", "assumptions_json": "[]",
            "trade_offs_json": "[]", "validation_status": "pending", "created_at": "2026-12-01T09:00:00+00:00"})


def test_failed_check_must_record_violation(b, pending):
    _, sid = pending
    with pytest.raises(DB_ERR):
        insert(b.conn, "constraint_results", {
            "scenario_id": sid, "check_name": "spend_limit", "passed": 0, "observed": "5850000",
            "threshold": "5000000", "violation": None, "detail_json": "{}",
            "evaluated_at": "2026-12-01T09:00:00+00:00"})


# ---- evidence ---------------------------------------------------------------------------
def test_approved_evidence_is_accepted(b):
    run_id = b.new_run()
    for rank in (1, 2, 3):
        insert(b.conn, "retrieved_evidence", b.evidence_row(run_id, rank=rank, chunk=(
            ("SUP-CONTRACT", 2, "alt"), ("SUP-POLICY", 3, "allow"), ("SOP-DISRUPTION", 1, "std"))[rank - 1],
            doc_type=(DocType.CONTRACT, DocType.SUPPLIER_POLICY, DocType.SOP)[rank - 1]))
    assert b.conn.execute("SELECT COUNT(*) FROM retrieved_evidence WHERE run_id = ?", (run_id,)).fetchone()[0] == 3


def test_rank_beyond_top_three_rejected(b):
    run_id = b.new_run()
    row = b.evidence_row(run_id)
    row["rank"] = 4
    with pytest.raises(DB_ERR):
        insert(b.conn, "retrieved_evidence", row)


def test_chunk_from_unapproved_document_rejected_even_if_row_claims_approved(b):
    run_id = b.new_run()
    row = b.evidence_row(run_id, chunk=("DRAFT-DOC", 1, "d1"), doc_type=DocType.SOP, tag=None, query_id="Q-COV")
    with pytest.raises(DB_ERR, match="approved policy sources"):
        insert(b.conn, "retrieved_evidence", row)


def test_citation_metadata_must_match_chunk(b):
    run_id = b.new_run()
    row = b.evidence_row(run_id)
    row["page"] = 2
    with pytest.raises(DB_ERR, match="metadata does not match"):
        insert(b.conn, "retrieved_evidence", row)


def test_evidence_is_append_only(b):
    run_id = b.new_run()
    insert(b.conn, "retrieved_evidence", b.evidence_row(run_id))
    with pytest.raises(DB_ERR, match="append-only"):
        b.conn.execute("UPDATE retrieved_evidence SET evidence_status = 'stale_review_expired'")
    with pytest.raises(DB_ERR, match="append-only"):
        b.conn.execute("DELETE FROM retrieved_evidence")


# ---- manifest tags -----------------------------------------------------------------------
def _tag(doc_id, version, section, tag, suppliers=None, modes=None):
    return {"doc_id": doc_id, "version": version, "section_id": section, "tag": tag,
            "scope_supplier_ids_json": suppliers, "scope_modes_json": modes}


def test_tag_not_allowed_on_wrong_doc_type(b):
    with pytest.raises(DB_ERR, match="not allowed for this document type"):
        insert(b.conn, "section_tags", _tag("SUP-POLICY", 3, "allow", EvidenceTag.EXPEDITED_AIR_FREIGHT.value,
                                            modes='["air"]'))


def test_air_tag_scope_must_be_air_only(b):
    with pytest.raises(DB_ERR, match="air only"):
        insert(b.conn, "section_tags", _tag("SOP-DISRUPTION", 1, "inv", "expedited_air_freight", modes='["air","sea"]'))


def test_standard_freight_cannot_cover_air(b):
    with pytest.raises(DB_ERR, match="sea/road/rail"):
        insert(b.conn, "section_tags", _tag("SOP-DISRUPTION", 1, "inv", "standard_freight", modes='["air"]'))


def test_freight_tags_require_modes_and_others_forbid_them(b):
    with pytest.raises(DB_ERR):
        insert(b.conn, "section_tags", _tag("SOP-DISRUPTION", 1, "inv", "standard_freight"))
    with pytest.raises(DB_ERR):
        insert(b.conn, "section_tags", _tag("SOP-DISRUPTION", 1, "air", "use_on_hand_inventory", modes='["air"]'))


def test_supplier_scope_only_on_alternate_sourcing(b):
    with pytest.raises(DB_ERR):
        insert(b.conn, "section_tags", _tag("SUP-POLICY", 3, "allow", "spend_approval_policy", suppliers='["S2"]'))
    insert(b.conn, "section_tags", _tag("SUP-POLICY", 3, "allow", "alternate_supplier_sourcing", suppliers='["S2"]'))
    row = b.conn.execute("SELECT scope_supplier_ids_json FROM chunk_tags WHERE chunk_id = ? AND tag = ?",
                         ("SUP-POLICY:v3:allow:c0", "alternate_supplier_sourcing")).fetchone()
    assert row[0] == '["S2"]'


def test_tags_are_immutable(b):
    with pytest.raises(DB_ERR, match="immutable"):
        b.conn.execute("UPDATE section_tags SET tag = 'expedited_air_freight'")


def test_only_one_active_index_build(b):
    with pytest.raises(DB_ERR):
        insert(b.conn, "index_builds", {
            "index_build_id": "IB2", "embedding_model": "m", "embedding_dim": 384, "normalized": 1,
            "distance": "ip", "chunk_size": 700, "chunk_overlap": 80, "source_versions_json": "[]",
            "manifest_sha256": "a" * 64, "index_file_sha256": "a" * 64, "built_at": "x", "is_active": 1})


def test_zero_capacity_supplier_is_valid_data(b):
    row = b.conn.execute("SELECT capacity_units FROM suppliers WHERE supplier_id = 'S0'").fetchone()
    assert row[0] == 0


def test_incomplete_supplier_record_rejected(db):
    with pytest.raises(DB_ERR):
        insert(db, "suppliers", {"supplier_id": "SX", "name": "No price", "allowlist_status": "approved",
                                 "lead_time_days": 3, "capacity_units": 10, "unit_price_cents": None, "risk_rating": 2})
