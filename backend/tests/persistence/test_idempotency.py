"""Safeguard S2: writes that can be repeated around an interrupt are idempotent at the
database level. An identical replay with ON CONFLICT DO NOTHING is a no-op; a plain
duplicate INSERT fails; a replay with different content is rejected."""

from __future__ import annotations

import sqlite3

import pytest

from models.domain import NodeEvent, ScenarioSelection, to_db_row
from models.enums import ApprovalDecision, ManualReviewAction, NodeEventStatus, NodeName

DB_ERR = (sqlite3.IntegrityError, sqlite3.DatabaseError)


def insert(conn, table, row, on_conflict=None):
    cols = ", ".join(row)
    params = ", ".join(f":{c}" for c in row)
    suffix = " ON CONFLICT DO NOTHING" if on_conflict == "nothing" else ""
    conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({params}){suffix}", row)


def n(conn, table, run_id):
    return conn.execute(f"SELECT COUNT(*) FROM {table} WHERE run_id = ?", (run_id,)).fetchone()[0]


def test_workflow_run_insert_is_idempotent(b):
    run_id = b.new_run()
    row = dict(b.run(run_id))
    insert(b.conn, "workflow_runs", row, "nothing")
    assert n(b.conn, "workflow_runs", run_id) == 1
    with pytest.raises(sqlite3.IntegrityError):
        insert(b.conn, "workflow_runs", row)


def test_approval_decision_replay_after_resume(b):
    run_id = b.new_run()
    sids = b.to_awaiting(run_id)
    first = b.approval_decision(run_id, ApprovalDecision.APPROVE, sids[0])
    # The node re-executes after a restart and writes the same decision again.
    replay = dict(to_db_row(first))
    insert(b.conn, "manager_decisions", replay, "nothing")
    assert n(b.conn, "manager_decisions", run_id) == 1
    with pytest.raises(sqlite3.IntegrityError):
        insert(b.conn, "manager_decisions", replay)
    # Replay is still recognised after the run moved on.
    insert(b.conn, "scenario_selections", to_db_row(ScenarioSelection(
        run_id=run_id, scenario_id=sids[0], approval_decision_seq=1, selected_at=b.tick())))
    b.set_run(run_id, status="in_progress")
    insert(b.conn, "manager_decisions", replay, "nothing")
    assert n(b.conn, "manager_decisions", run_id) == 1


@pytest.mark.parametrize(
    "change",
    [{"decision": "reject", "scenario_id": None}, {"scenario_id": "OTHER"}, {"rationale": "A different rationale text."},
     {"actor_id": "mgr_off"}, {"decision_seq": 1, "interrupt_id": "different-interrupt"}],
)
def test_conflicting_decision_replay_is_rejected(b, change):
    run_id = b.new_run()
    sids = b.to_awaiting(run_id)
    first = b.approval_decision(run_id, ApprovalDecision.APPROVE, sids[0])
    replay = dict(to_db_row(first), **change)
    if replay.get("scenario_id") == "OTHER":
        replay["scenario_id"] = sids[1]
    # Rejected either by the replay guard or by the sequence rule (several triggers may veto;
    # SQLite does not guarantee which fires first). What matters: it is never silently ignored.
    with pytest.raises(DB_ERR, match="conflicting decision replay|decision_seq must be sequential"):
        insert(b.conn, "manager_decisions", replay, "nothing")
    assert n(b.conn, "manager_decisions", run_id) == 1


def test_manual_review_case_and_decision_replay(b):
    run_id = b.new_run()
    seq = b.open_review(run_id)
    case_row = dict(b.conn.execute("SELECT * FROM manual_review_cases WHERE run_id = ?", (run_id,)).fetchone())
    insert(b.conn, "manual_review_cases", case_row, "nothing")  # node re-runs before interrupt
    assert n(b.conn, "manual_review_cases", run_id) == 1
    d = b.review_decision(run_id, seq, ManualReviewAction.CLOSE)
    insert(b.conn, "manager_decisions", to_db_row(d), "nothing")
    assert n(b.conn, "manager_decisions", run_id) == 1


def test_scenario_and_validation_rows_replay(b):
    run_id = b.new_run()
    budget, attempt = b.start_attempt(run_id)
    sid = b.add_scenario(run_id, budget, attempt, 0)
    b.add_scenario(run_id, budget, attempt, 0, on_conflict="nothing")  # node re-runs
    assert n(b.conn, "response_scenarios", run_id) == 1
    assert b.conn.execute("SELECT COUNT(*) FROM scenario_actions WHERE scenario_id = ?", (sid,)).fetchone()[0] == 1
    b.record_checks(sid)
    row = dict(b.conn.execute("SELECT * FROM constraint_results WHERE scenario_id = ? AND check_name = 'stock'",
                              (sid,)).fetchone())
    insert(b.conn, "constraint_results", row, "nothing")
    assert b.conn.execute("SELECT COUNT(*) FROM constraint_results WHERE scenario_id = ?", (sid,)).fetchone()[0] == 4


def test_generation_attempt_replay(b):
    run_id = b.new_run()
    b.start_attempt(run_id)
    row = dict(b.conn.execute("SELECT * FROM generation_attempts WHERE run_id = ?", (run_id,)).fetchone())
    insert(b.conn, "generation_attempts", row, "nothing")
    assert n(b.conn, "generation_attempts", run_id) == 1
    b.conn.execute("UPDATE generation_attempts SET outcome = 'scenarios_generated', prompt_tokens = 5000 "
                   "WHERE run_id = ?", (run_id,))
    with pytest.raises(DB_ERR, match="outcome once"):
        b.conn.execute("UPDATE generation_attempts SET outcome = 'provider_error' WHERE run_id = ?", (run_id,))


def test_evidence_replay(b):
    run_id = b.new_run()
    row = b.evidence_row(run_id)
    insert(b.conn, "retrieved_evidence", row)
    insert(b.conn, "retrieved_evidence", row, "nothing")
    assert n(b.conn, "retrieved_evidence", run_id) == 1
    dup_chunk = dict(row, rank=2)  # same chunk twice for one query
    with pytest.raises(sqlite3.IntegrityError):
        insert(b.conn, "retrieved_evidence", dup_chunk)


def test_node_event_upsert_and_transitions(b):
    run_id = b.new_run()
    ev = to_db_row(NodeEvent(run_id=run_id, step=7, node=NodeName.MANAGER_APPROVAL,
                             status=NodeEventStatus.STARTED, started_at=b.tick()))
    insert(b.conn, "node_events", ev)
    insert(b.conn, "node_events", ev, "nothing")  # re-execution after resume
    assert n(b.conn, "node_events", run_id) == 1
    b.conn.execute("UPDATE node_events SET status = 'interrupted' WHERE run_id = ?", (run_id,))
    b.conn.execute("UPDATE node_events SET status = 'interrupted' WHERE run_id = ?", (run_id,))  # same-status replay
    b.conn.execute("UPDATE node_events SET status = 'succeeded' WHERE run_id = ?", (run_id,))
    with pytest.raises(DB_ERR, match="invalid node event status transition"):
        b.conn.execute("UPDATE node_events SET status = 'failed' WHERE run_id = ?", (run_id,))


def test_selection_and_report_replays(b):
    run_id = b.new_run()
    selected = b.approve_and_report(run_id)
    sel = dict(b.conn.execute("SELECT * FROM scenario_selections WHERE run_id = ?", (run_id,)).fetchone())
    rep = dict(b.conn.execute("SELECT * FROM reports WHERE run_id = ?", (run_id,)).fetchone())
    insert(b.conn, "scenario_selections", sel, "nothing")
    insert(b.conn, "reports", rep, "nothing")
    assert n(b.conn, "scenario_selections", run_id) == 1 and n(b.conn, "reports", run_id) == 1
    other = b.conn.execute("SELECT scenario_id FROM response_scenarios WHERE run_id = ? AND scenario_id <> ? LIMIT 1",
                           (run_id, selected)).fetchone()[0]
    with pytest.raises(DB_ERR, match="different scenario is already selected"):
        insert(b.conn, "scenario_selections", dict(sel, scenario_id=other), "nothing")
    with pytest.raises(DB_ERR, match="different report"):
        insert(b.conn, "reports", dict(rep, report_json='{"tampered":true}'), "nothing")


def test_decision_sequence_cannot_skip(b):
    run_id = b.new_run()
    sids = b.to_awaiting(run_id)
    with pytest.raises(DB_ERR, match="sequential"):
        b.approval_decision(run_id, ApprovalDecision.APPROVE, sids[0], seq=5)
