"""Keep Python enums and SQL CHECK constraints in sync, and prove the schema can represent
all eight BRD nodes, both control paths and every status vocabulary."""

from __future__ import annotations

import re
import sqlite3

import pytest

from models.enums import (
    BRD_NODES,
    CONTROL_NODES,
    AllowlistStatus,
    ApprovalDecision,
    CheckName,
    ChunkEvidenceStatus,
    DocApprovalStatus,
    DocType,
    EvidenceAssessmentStatus,
    EvidenceTag,
    GenerationOutcome,
    GenerationTrigger,
    ManualReviewAction,
    ManualReviewReason,
    ManualReviewStatus,
    NodeEventStatus,
    NodeName,
    Role,
    ScenarioValidationStatus,
    Severity,
    TransportMode,
    WorkflowStatus,
)


def check_values(conn: sqlite3.Connection, table: str, column: str) -> set[str]:
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (table,)).fetchone()[0]
    match = re.search(rf"\b{column}\b[^,]*?CHECK \({column}(?: IS NULL OR {column})? IN \(([^)]*)\)", sql, re.S)
    assert match, f"no IN-list CHECK for {table}.{column}"
    return set(re.findall(r"'([^']+)'", match.group(1)))


CASES = [
    ("users", "role", Role),
    ("suppliers", "allowlist_status", AllowlistStatus),
    ("logistics_options", "mode", TransportMode),
    ("policy_sources", "doc_type", DocType),
    ("policy_sources", "approval_status", DocApprovalStatus),
    ("section_tags", "tag", EvidenceTag),
    ("workflow_runs", "status", WorkflowStatus),
    ("workflow_runs", "current_node", NodeName),
    ("disruptions", "severity", Severity),
    ("node_events", "node", NodeName),
    ("node_events", "status", NodeEventStatus),
    ("retrieved_evidence", "evidence_status", ChunkEvidenceStatus),
    ("evidence_assessments", "status", EvidenceAssessmentStatus),
    ("generation_attempts", "trigger", GenerationTrigger),
    ("generation_attempts", "outcome", GenerationOutcome),
    ("response_scenarios", "validation_status", ScenarioValidationStatus),
    ("constraint_results", "check_name", CheckName),
    ("manual_review_cases", "reason_code", ManualReviewReason),
    ("manual_review_cases", "status", ManualReviewStatus),
]


@pytest.mark.parametrize(("table", "column", "enum_cls"), CASES)
def test_check_constraint_matches_enum(db, table, column, enum_cls):
    assert check_values(db, table, column) == {m.value for m in enum_cls}


def test_decision_column_covers_approval_and_manual_review_vocabularies(db):
    values = check_values(db, "manager_decisions", "decision")
    assert values == {m.value for m in ApprovalDecision} | {m.value for m in ManualReviewAction}
    assert {m.value for m in ApprovalDecision} == {"approve", "reject", "request_changes"}


def test_eight_brd_nodes_and_two_control_paths():
    assert [n.value for n in BRD_NODES] == [
        "signal_intake", "supplier_context", "policy_retrieval", "scenario_generation",
        "constraint_validation", "risk_comparison", "manager_approval", "reporting",
    ]
    assert [n.value for n in CONTROL_NODES] == ["manual_review", "controlled_error"]
    assert len(NodeName) == 10
