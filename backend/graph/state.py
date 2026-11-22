"""Shared, typed LangGraph state (BRD section 6; plan section 7.1).

Only JSON-serialisable values (dict, list, str, int, float, bool, None) are stored, so
checkpoints remain readable across library versions. Pydantic models are used at node
boundaries and converted with ``model_dump(mode="json")`` before entering state.
``node_history`` is the only append-only (reducer) channel.
"""

from __future__ import annotations

import json
import operator
from typing import Annotated, Any, TypedDict

from models.enums import WorkflowStatus


class WorkflowState(TypedDict, total=False):
    # identity and config snapshot
    run_id: str
    actor_id: str
    config: dict[str, Any]
    model_config: dict[str, Any]
    # [BRD 6] case input
    raw_input: dict[str, Any]
    case_input: dict[str, Any] | None
    # [BRD 6] supplier context
    supplier_context: dict[str, Any]
    data_flags: list[dict[str, Any]]
    # [BRD 6] approved knowledge references, chunks, vector-index metadata, retrieved evidence
    knowledge_refs: list[dict[str, Any]]
    index_metadata: dict[str, Any]
    retrieval_round: int
    retrieval_queries: list[dict[str, Any]]
    retrieved_evidence: list[dict[str, Any]]
    usable_chunk_ids: list[str]
    evidence_assessment: dict[str, Any]
    # generation budget (D2, plan section 10)
    budget_seq: int
    attempt_in_budget: int
    total_generation_attempts: int
    pending_generation_trigger: str
    generation_feedback: list[dict[str, Any]]
    # [BRD 6] agent outputs
    scenarios: list[dict[str, Any]]
    # [BRD 6] validation status
    constraint_results: list[dict[str, Any]]
    evidence_checks: list[dict[str, Any]]
    feasible_scenario_ids: list[str]
    comparison: dict[str, Any] | None
    # [BRD 6] manager decision / manual review
    decision_seq: int
    manager_decision: dict[str, Any] | None
    review_seq: int
    manual_review_retries_used: int
    manual_review: dict[str, Any] | None
    selected_scenario_id: str | None  # written ONLY by manager_approval on approve
    # [BRD 6] workflow status and final report
    workflow_status: str
    route: str | None
    error: dict[str, Any] | None
    final_report: dict[str, Any] | None
    node_history: Annotated[list[dict[str, Any]], operator.add]


# BRD section 6 lists what shared state must contain; each item maps to these keys.
BRD_STATE_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "case input": ("raw_input", "case_input"),
    "approved knowledge references": ("knowledge_refs",),
    "chunks": ("retrieved_evidence",),
    "vector-index metadata": ("index_metadata",),
    "retrieved evidence": ("retrieved_evidence", "evidence_assessment", "usable_chunk_ids"),
    "agent outputs": ("supplier_context", "data_flags", "scenarios", "comparison"),
    "validation status": ("constraint_results", "evidence_checks", "feasible_scenario_ids"),
    "manager decision": ("manager_decision", "manual_review", "selected_scenario_id"),
    "workflow status": ("workflow_status", "node_history", "error"),
    "final report": ("final_report",),
}


def make_initial_state(
    *,
    run_id: str,
    actor_id: str,
    config: dict[str, Any],
    model_config: dict[str, Any],
    raw_input: dict[str, Any],
) -> WorkflowState:
    """Initial state for a new run. Every key is present so nodes never see missing keys."""
    state: WorkflowState = {
        "run_id": run_id,
        "actor_id": actor_id,
        "config": dict(config),
        "model_config": dict(model_config),
        "raw_input": dict(raw_input),
        "case_input": None,
        "supplier_context": {},
        "data_flags": [],
        "knowledge_refs": [],
        "index_metadata": {},
        "retrieval_round": 0,
        "retrieval_queries": [],
        "retrieved_evidence": [],
        "usable_chunk_ids": [],
        "evidence_assessment": {},
        "budget_seq": 1,
        "attempt_in_budget": 0,
        "total_generation_attempts": 0,
        "pending_generation_trigger": "initial",
        "generation_feedback": [],
        "scenarios": [],
        "constraint_results": [],
        "evidence_checks": [],
        "feasible_scenario_ids": [],
        "comparison": None,
        "decision_seq": 0,
        "manager_decision": None,
        "review_seq": 0,
        "manual_review_retries_used": 0,
        "manual_review": None,
        "selected_scenario_id": None,
        "workflow_status": WorkflowStatus.IN_PROGRESS.value,
        "route": None,
        "error": None,
        "final_report": None,
        "node_history": [],
    }
    assert_json_serialisable(state)
    return state


def assert_json_serialisable(state: dict[str, Any]) -> None:
    """Raise TypeError if any value would not survive a JSON round trip unchanged."""
    encoded = json.dumps(state, sort_keys=True, allow_nan=False)
    if json.loads(encoded) != state:
        raise TypeError("state does not round-trip through JSON unchanged")
