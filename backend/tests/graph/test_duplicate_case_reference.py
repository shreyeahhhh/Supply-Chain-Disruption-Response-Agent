"""Duplicate case-reference protection (migration 0003).

Policy: a case reference may have at most one run that is in_progress, awaiting_approval, manual_review or
completed. A new run for the same reference is allowed once earlier runs are failed, closed or escalated.
A refused duplicate creates no run, and the database triggers enforce the same rule.
"""

from __future__ import annotations

import sqlite3
import threading

import pytest

from graph.errors import DuplicateCaseReference
from tests.support.graph import MANAGER, RATIONALE


def runs_for(w, case_id: str) -> list[str]:
    return [r.run_id for r in w.repos.runs.list_runs_for_case(case_id)]


def test_sequential_duplicate_is_refused_and_creates_no_run(world_factory):
    w = world_factory("DEMO-001")
    first = w.start("DEMO-001")
    assert first.status == "awaiting_approval"
    before = w.count("workflow_runs")
    with pytest.raises(DuplicateCaseReference) as exc:
        w.start("DEMO-001")
    assert exc.value.status == 409
    assert (exc.value.existing_run_id, exc.value.existing_status) == (first.run_id, "awaiting_approval")
    assert w.count("workflow_runs") == before  # nothing was created
    assert runs_for(w, "DEMO-001") == [first.run_id]
    assert w.runner.snapshot(first.run_id).status == "awaiting_approval"  # the original run is untouched


def test_a_completed_case_reference_cannot_be_reused(world_factory):
    w = world_factory("DEMO-001")
    first = w.start("DEMO-001")
    w.runner.decide(first.run_id, actor_id=MANAGER, decision="approve",
                    scenario_id=first.pending["feasible_scenario_ids"][0], rationale=RATIONALE)
    assert w.runner.snapshot(first.run_id).status == "completed"
    with pytest.raises(DuplicateCaseReference) as exc:
        w.start("DEMO-001")
    assert exc.value.existing_status == "completed"


@pytest.mark.parametrize("action, status", [("close", "closed"), ("escalate", "escalated")])
def test_retry_is_allowed_after_a_closed_or_escalated_run(world_factory, action, status):
    w = world_factory("DEMO-003")
    first = w.start("DEMO-003")
    assert first.status == "manual_review"
    with pytest.raises(DuplicateCaseReference):  # still under further review
        w.start("DEMO-003")
    assert w.runner.review(first.run_id, actor_id=MANAGER, action=action, rationale=RATIONALE).status == status
    retry = w.start("DEMO-003")
    assert retry.run_id != first.run_id
    assert runs_for(w, "DEMO-003") == [first.run_id, retry.run_id]  # history kept: both runs remain
    assert w.runner.snapshot(first.run_id).status == status


def test_retry_is_allowed_after_a_signal_rejected_at_intake(world_factory):
    w = world_factory("DEMO-001")
    rejected = w.start("DEMO-001", affected_supplier_id="SUP-NOPE")  # unknown supplier: controlled error
    assert rejected.status == "failed"
    retry = w.start("DEMO-001")
    assert retry.status == "awaiting_approval" and retry.run_id != rejected.run_id
    assert w.repos.runs.get_run(rejected.run_id).status.value == "failed"  # the failed attempt is kept


def test_unreadable_signals_are_not_blocked_by_or_blocking_a_reference(world_factory):
    w = world_factory("DEMO-001")
    active = w.start("DEMO-001")
    bad = w.start("DEMO-001", content=b"{not json")  # no readable case reference: intake rejects it
    assert bad.status == "failed"
    assert runs_for(w, "DEMO-001") == [active.run_id]


def test_concurrent_duplicate_submissions_create_exactly_one_run(world_factory):
    w = world_factory("DEMO-001")
    threads, barrier = 6, threading.Barrier(6)
    started, refused, errors = [], [], []

    def submit():
        barrier.wait()
        try:
            started.append(w.start("DEMO-001").run_id)
        except DuplicateCaseReference as exc:
            refused.append(exc.existing_run_id)
        except Exception as exc:  # pragma: no cover - surfaced by the assertion below
            errors.append(repr(exc))

    workers = [threading.Thread(target=submit) for _ in range(threads)]
    for t in workers:
        t.start()
    for t in workers:
        t.join(timeout=120)
    assert errors == []
    assert len(started) == 1 and len(refused) == threads - 1
    assert set(refused) == set(started)  # every refusal points at the single run that won
    assert runs_for(w, "DEMO-001") == started
    assert w.count("workflow_runs") == 1


def test_database_triggers_refuse_moving_or_deleting_a_held_claim(world_factory):
    w = world_factory("DEMO-001")
    held = w.start("DEMO-001")
    other = w.start("DEMO-001", reference="DEMO-001-OTHER")
    conn = sqlite3.connect(w.settings.app_db_path)
    try:
        with pytest.raises(sqlite3.IntegrityError, match="duplicate case reference"):
            conn.execute("UPDATE case_reference_claims SET run_id = ? WHERE case_id = 'DEMO-001'", (other.run_id,))
        with pytest.raises(sqlite3.IntegrityError, match="never deleted"):
            conn.execute("DELETE FROM case_reference_claims WHERE case_id = 'DEMO-001'")
        # A claim cannot be inserted for a reference whose recorded disruption belongs to a blocking run
        # (this also protects runs created before migration 0003, which have no claim row).
        conn.execute("DROP TRIGGER case_reference_claims_no_delete")  # test-only: simulate a pre-0003 database
        conn.execute("DELETE FROM case_reference_claims WHERE case_id = 'DEMO-001'")
        with pytest.raises(sqlite3.IntegrityError, match="duplicate case reference"):
            conn.execute("INSERT INTO case_reference_claims VALUES ('DEMO-001', ?, '2026-11-25T00:00:00+00:00')",
                         (other.run_id,))
        conn.rollback()
    finally:
        conn.close()
    assert w.repos.runs.blocking_run_for_case("DEMO-001") == (held.run_id, "awaiting_approval")
