from __future__ import annotations

import json
import operator
import typing

import pytest

from graph.state import BRD_STATE_REQUIREMENTS, WorkflowState, assert_json_serialisable, make_initial_state
from models.enums import ALLOWED_STATUS_TRANSITIONS, TERMINAL_STATUSES, WorkflowStatus

RUN = "1b4e28ba-2fa1-41d2-883f-0016d3cca427"


def initial():
    return make_initial_state(run_id=RUN, actor_id="biz1", config={"top_k": 3},
                              model_config={"llm_model": "openai/gpt-oss-120b"},
                              raw_input={"filename": "DEMO-001.json", "size_bytes": 512})


def test_initial_state_has_every_declared_key():
    assert set(initial()) == set(WorkflowState.__annotations__)


def test_initial_state_values():
    s = initial()
    assert s["workflow_status"] == "in_progress"
    assert (s["budget_seq"], s["attempt_in_budget"], s["decision_seq"], s["review_seq"]) == (1, 0, 0, 0)
    assert s["selected_scenario_id"] is None and s["final_report"] is None


def test_state_round_trips_through_json():
    s = initial()
    assert json.loads(json.dumps(s)) == s


def test_non_json_values_rejected():
    s = dict(initial())
    s["scenarios"] = [{"value": {1, 2}}]
    with pytest.raises(TypeError):
        assert_json_serialisable(s)
    s["scenarios"] = [{"value": float("nan")}]
    with pytest.raises(ValueError):
        assert_json_serialisable(s)


def test_brd_section_6_contents_are_represented():
    keys = set(WorkflowState.__annotations__)
    for requirement, fields in BRD_STATE_REQUIREMENTS.items():
        assert set(fields) <= keys, requirement


def test_node_history_is_the_only_append_only_channel():
    hints = typing.get_type_hints(WorkflowState, include_extras=True)
    reducers = {k for k, v in hints.items() if typing.get_origin(v) is typing.Annotated}
    assert reducers == {"node_history"}
    assert typing.get_args(hints["node_history"])[1] is operator.add


def test_selection_is_separate_from_feasibility_and_comparison():
    keys = set(WorkflowState.__annotations__)
    assert {"selected_scenario_id", "feasible_scenario_ids", "comparison"} <= keys


def test_status_machine_mirrors_database():
    for terminal in TERMINAL_STATUSES:
        assert ALLOWED_STATUS_TRANSITIONS[terminal] == frozenset()
    assert WorkflowStatus.COMPLETED not in ALLOWED_STATUS_TRANSITIONS[WorkflowStatus.MANUAL_REVIEW]
    assert WorkflowStatus.COMPLETED not in ALLOWED_STATUS_TRANSITIONS[WorkflowStatus.AWAITING_APPROVAL]
