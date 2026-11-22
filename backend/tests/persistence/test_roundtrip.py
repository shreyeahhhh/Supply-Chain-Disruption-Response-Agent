"""Pydantic model -> SQLite row -> Pydantic model round trips for the BRD §9 entities."""

from __future__ import annotations

import pytest

from models.domain import (
    ConstraintResult,
    Disruption,
    EvidenceCheck,
    InventoryItem,
    LogisticsOption,
    ManagerDecision,
    ManualReviewCase,
    PolicySource,
    Report,
    ResponseScenario,
    RetrievedEvidence,
    ScenarioAction,
    ScenarioSelection,
    SectionTag,
    Supplier,
    User,
    WorkflowRun,
    from_db_row,
    to_db_row,
)
from models.enums import ApprovalDecision, ManualReviewAction


def fetch(conn, sql, params=()):
    return dict(conn.execute(sql, params).fetchone())


@pytest.mark.parametrize(
    ("model_cls", "sql", "params"),
    [
        (User, "SELECT * FROM users WHERE user_id = ?", ("mgr1",)),
        (Supplier, "SELECT * FROM suppliers WHERE supplier_id = ?", ("S4",)),
        (InventoryItem, "SELECT * FROM inventory_items WHERE item_id = ?", ("ITEM-A",)),
        (LogisticsOption, "SELECT * FROM logistics_options WHERE option_id = ?", ("L1",)),
        (PolicySource, "SELECT * FROM policy_sources WHERE doc_id = ?", ("SUP-POLICY",)),
    ],
)
def test_reference_entities_round_trip(b, model_cls, sql, params):
    row = fetch(b.conn, sql, params)
    model = from_db_row(model_cls, row)
    assert to_db_row(model) == row


def test_section_tag_round_trip_with_scope(b):
    row = fetch(b.conn, "SELECT * FROM section_tags WHERE section_id = 'std'")
    tag = from_db_row(SectionTag, row, extra={"doc_type": "sop"})
    assert {m.value for m in tag.scope_modes} == {"road", "sea"}
    assert to_db_row(tag, exclude=("doc_type",)) == row


def test_run_and_disruption_round_trip(b):
    run_id = b.new_run()
    run = from_db_row(WorkflowRun, fetch(b.conn, "SELECT * FROM workflow_runs WHERE run_id = ?", (run_id,)))
    assert run.config["top_k"] == 3 and run.llm_provider == "groq"
    dis = from_db_row(Disruption, fetch(b.conn, "SELECT * FROM disruptions WHERE run_id = ?", (run_id,)))
    assert dis.approved_spend_limit_cents == 5_000_000 and dis.affected_supplier_remaining_capacity == 0


def test_scenario_validation_decision_selection_report_round_trip(b):
    run_id = b.new_run()
    selected = b.approve_and_report(run_id)
    s_row = fetch(b.conn, "SELECT * FROM response_scenarios WHERE scenario_id = ?", (selected,))
    actions = tuple(
        from_db_row(ScenarioAction, dict(r))
        for r in b.conn.execute("SELECT * FROM scenario_actions WHERE scenario_id = ? ORDER BY action_idx", (selected,))
    )
    scenario = from_db_row(ResponseScenario, s_row, extra={"actions": actions})
    assert scenario.validation_status.value == "feasible" and scenario.evidence_supported is True
    assert to_db_row(scenario, exclude=("actions",)) == s_row

    results = [from_db_row(ConstraintResult, dict(r))
               for r in b.conn.execute("SELECT * FROM constraint_results WHERE scenario_id = ?", (selected,))]
    assert {r.check_name.value for r in results} == {"stock", "lead_time", "spend_limit", "supplier_allowlist"}
    checks = [from_db_row(EvidenceCheck, dict(r))
              for r in b.conn.execute("SELECT * FROM evidence_checks WHERE scenario_id = ?", (selected,))]
    assert all(c.passed for c in checks)

    d = from_db_row(ManagerDecision, fetch(b.conn, "SELECT * FROM manager_decisions WHERE run_id = ?", (run_id,)))
    assert d.decision == ApprovalDecision.APPROVE and d.actor_id == "mgr1" and d.decided_at.tzinfo is not None
    sel = from_db_row(ScenarioSelection, fetch(b.conn, "SELECT * FROM scenario_selections WHERE run_id = ?", (run_id,)))
    rep = from_db_row(Report, fetch(b.conn, "SELECT * FROM reports WHERE run_id = ?", (run_id,)))
    assert sel.scenario_id == rep.selected_scenario_id == selected


def test_manual_review_round_trip(b):
    run_id = b.new_run()
    seq = b.open_review(run_id)
    d = b.review_decision(run_id, seq, ManualReviewAction.REGENERATE)
    case = from_db_row(ManualReviewCase, fetch(b.conn, "SELECT * FROM manual_review_cases WHERE run_id = ?", (run_id,)))
    assert ManualReviewAction.REGENERATE in case.allowed_actions
    stored = from_db_row(ManagerDecision, fetch(b.conn, "SELECT * FROM manager_decisions WHERE run_id = ?", (run_id,)))
    assert stored == d and stored.grants_new_budget is True


def test_evidence_round_trip(b):
    run_id = b.new_run()
    row = b.evidence_row(run_id)
    b.conn.execute(f"INSERT INTO retrieved_evidence ({', '.join(row)}) VALUES ({', '.join(':' + c for c in row)})", row)
    ev = from_db_row(RetrievedEvidence, fetch(b.conn, "SELECT * FROM retrieved_evidence WHERE run_id = ?", (run_id,)))
    assert (ev.doc_name, ev.version, ev.page, ev.rank, ev.approval_status.value) == ("Sup-Contract", 2, 1, 1, "approved")
