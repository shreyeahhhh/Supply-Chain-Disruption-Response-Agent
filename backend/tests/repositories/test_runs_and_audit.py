from __future__ import annotations

import pytest

from models.domain import RunError
from models.enums import NodeEventStatus, NodeName, WorkflowStatus
from persistence.errors import ConflictingWriteError, ConstraintViolationError, RecordNotFoundError, StateConflictError
from persistence.repositories import WriteResult


def test_create_run_creates_initial_budget(flow):
    run_id = flow.new_run()
    run = flow.repos.runs.get_run(run_id)
    assert run.status == WorkflowStatus.IN_PROGRESS and run.budget_seq == 1
    budgets = flow.repos.generation.list_budgets(run_id)
    assert [(b.budget_seq, b.granted_by.value, b.max_attempts) for b in budgets] == [(1, "initial", 2)]
    assert flow.repos.runs.get_disruption(run_id).case_id == "DEMO-001"


def test_create_run_replay_and_conflict(flow):
    run_id = flow.new_run()
    run = flow.repos.runs.get_run(run_id)
    assert flow.repos.runs.create_run(run.model_copy(update={"created_at": flow.clock()})) == WriteResult.ALREADY_PRESENT
    with pytest.raises(ConflictingWriteError):
        flow.repos.runs.create_run(run.model_copy(update={"llm_model": "openai/gpt-oss-20b"}))


def test_one_case_many_runs_with_separate_histories(flow):
    first, second = flow.new_run("DEMO-001"), flow.new_run("DEMO-001")
    other = flow.new_run("DEMO-002")
    runs = flow.repos.runs.list_runs_for_case("DEMO-001")
    assert [r.run_id for r in runs] == [first, second]
    flow.repos.audit.record_node_started(flow.node_started(first, 0, NodeName.SIGNAL_INTAKE))
    assert len(flow.repos.audit.get_history(first).node_events) == 1
    assert flow.repos.audit.get_history(second).node_events == []
    assert other not in {r.run_id for r in runs}


def test_disruption_replay_and_conflict(flow):
    run_id = flow.new_run()
    assert flow.repos.runs.record_disruption(flow.disruption(run_id)) == WriteResult.ALREADY_PRESENT
    changed = flow.disruption(run_id).model_copy(update={"required_demand_units": 999})
    with pytest.raises(ConflictingWriteError):
        flow.repos.runs.record_disruption(changed)


def test_missing_records(flow):
    with pytest.raises(RecordNotFoundError):
        flow.repos.runs.get_run("1b4e28ba-2fa1-41d2-883f-0016d3cca427")
    with pytest.raises(RecordNotFoundError):
        flow.repos.runs.get_disruption("1b4e28ba-2fa1-41d2-883f-0016d3cca427")
    with pytest.raises(RecordNotFoundError):
        flow.repos.runs.transition_status("1b4e28ba-2fa1-41d2-883f-0016d3cca427", WorkflowStatus.FAILED)
    with pytest.raises(RecordNotFoundError):
        flow.repos.runs.update_progress("1b4e28ba-2fa1-41d2-883f-0016d3cca427", current_node=NodeName.REPORTING)
    with pytest.raises(RecordNotFoundError):
        flow.repos.audit.get_history("1b4e28ba-2fa1-41d2-883f-0016d3cca427")


def test_transition_is_idempotent_and_checked(flow):
    run_id = flow.new_run()
    assert flow.repos.runs.transition_status(run_id, WorkflowStatus.IN_PROGRESS) is False  # already there
    with pytest.raises(StateConflictError):
        flow.repos.runs.transition_status(run_id, WorkflowStatus.FAILED, expected_from=WorkflowStatus.MANUAL_REVIEW)
    with pytest.raises(StateConflictError):
        flow.repos.runs.transition_status(run_id, WorkflowStatus.CLOSED)  # not an allowed transition
    with pytest.raises(ConstraintViolationError):
        flow.repos.runs.transition_status(run_id, WorkflowStatus.AWAITING_APPROVAL)  # DB precondition: no feasible
    assert flow.repos.runs.get_run(run_id).status == WorkflowStatus.IN_PROGRESS
    assert flow.repos.runs.transition_status(run_id, WorkflowStatus.FAILED, current_node=NodeName.CONTROLLED_ERROR)
    assert flow.repos.runs.get_run(run_id).current_node == NodeName.CONTROLLED_ERROR


def test_update_progress_allows_only_progress_fields(flow):
    run_id = flow.new_run()
    with pytest.raises(ValueError):
        flow.repos.runs.update_progress(run_id, status="completed")
    with pytest.raises(ValueError):
        flow.repos.runs.update_progress(run_id, max_scenario_attempts=5)
    flow.repos.runs.update_progress(run_id, current_node=NodeName.SUPPLIER_CONTEXT)
    with pytest.raises(ConstraintViolationError):
        flow.repos.runs.update_progress(run_id, attempt_in_budget=9)  # CHECK: exceeds limit


def test_list_runs(flow):
    ids = {flow.new_run() for _ in range(3)}
    assert {r.run_id for r in flow.repos.runs.list_runs()} == ids
    assert flow.repos.runs.list_runs(status=WorkflowStatus.COMPLETED) == []
    with pytest.raises(ValueError):
        flow.repos.runs.list_runs(limit=0)


# ---- audit -------------------------------------------------------------------------------
def test_node_event_lifecycle_and_replay(flow):
    run_id = flow.new_run()
    started = flow.node_started(run_id, 7, NodeName.MANAGER_APPROVAL)
    assert flow.repos.audit.record_node_started(started) == WriteResult.INSERTED
    flow.repos.audit.record_node_finished(run_id, 7, NodeName.MANAGER_APPROVAL, NodeEventStatus.INTERRUPTED,
                                          finished_at=None)
    # Re-executed after resume: same step, new timestamp -> recognised, status kept.
    replay = flow.node_started(run_id, 7, NodeName.MANAGER_APPROVAL)
    assert flow.repos.audit.record_node_started(replay) == WriteResult.ALREADY_PRESENT
    assert flow.repos.audit.list_node_events(run_id)[0].status == NodeEventStatus.INTERRUPTED
    flow.repos.audit.record_node_finished(run_id, 7, NodeName.MANAGER_APPROVAL, NodeEventStatus.SUCCEEDED,
                                          finished_at=flow.clock(), route="approve", detail={"scenario": "x"})
    ev = flow.repos.audit.list_node_events(run_id)[0]
    assert (ev.status, ev.route, ev.detail) == (NodeEventStatus.SUCCEEDED, "approve", {"scenario": "x"})
    with pytest.raises(ConstraintViolationError):
        flow.repos.audit.record_node_finished(run_id, 7, NodeName.MANAGER_APPROVAL, NodeEventStatus.FAILED,
                                              finished_at=flow.clock())
    with pytest.raises(RecordNotFoundError):
        flow.repos.audit.record_node_finished(run_id, 99, NodeName.REPORTING, NodeEventStatus.SUCCEEDED,
                                              finished_at=flow.clock())


def test_run_error_recorded_once(flow):
    run_id = flow.new_run()
    err = RunError(run_id=run_id, step=1, node=NodeName.SIGNAL_INTAKE, error_code="invalid_input",
                   message="schema validation failed", created_at=flow.clock())
    assert flow.repos.audit.record_error(err) == WriteResult.INSERTED
    assert flow.repos.audit.record_error(err.model_copy(update={"created_at": flow.clock()})) == WriteResult.ALREADY_PRESENT
    assert len(flow.repos.audit.get_history(run_id).errors) == 1
