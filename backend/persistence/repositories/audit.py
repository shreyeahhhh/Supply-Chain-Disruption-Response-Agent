"""Node events, run errors and the consolidated run history (BRD §9 WorkflowRun audit)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from models.domain import (
    Disruption,
    GenerationAttempt,
    GenerationBudget,
    ManagerDecision,
    ManualReviewCase,
    NodeEvent,
    ReviewConsultation,
    RunError,
    WorkflowRun,
    from_db_row,
    to_db_row,
)
from models.enums import NodeEventStatus, NodeName
from persistence.errors import RecordNotFoundError
from persistence.repositories._base import BaseRepository, WriteResult


@dataclass(frozen=True)
class RunHistory:
    run: WorkflowRun
    disruption: Disruption | None
    node_events: list[NodeEvent] = field(default_factory=list)
    errors: list[RunError] = field(default_factory=list)
    budgets: list[GenerationBudget] = field(default_factory=list)
    attempts: list[GenerationAttempt] = field(default_factory=list)
    decisions: list[ManagerDecision] = field(default_factory=list)
    review_cases: list[ManualReviewCase] = field(default_factory=list)
    consultations: list[ReviewConsultation] = field(default_factory=list)


class AuditRepository(BaseRepository):
    def record_node_started(self, event: NodeEvent) -> WriteResult:
        """Insert-or-ignore: a node re-executed after an interrupt keeps its existing event row."""
        if event.status != NodeEventStatus.STARTED:
            raise ValueError("record_node_started expects status 'started'")
        with self.db.transaction() as conn:
            return self._insert_idempotent(conn, "node_events", to_db_row(event), ("run_id", "step", "node"),
                                           compare_exclude=frozenset({"started_at", "status", "route", "detail_json",
                                                                      "finished_at"}))

    def record_node_finished(
        self,
        run_id: str,
        step: int,
        node: NodeName,
        status: NodeEventStatus,
        *,
        finished_at: datetime | None,
        route: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        if status == NodeEventStatus.STARTED:
            raise ValueError("use record_node_started for 'started'")
        values = {
            "status": status.value,
            "route": route,
            "detail_json": None if detail is None else json.dumps(detail, sort_keys=True),
            "finished_at": None if finished_at is None else finished_at.isoformat(),
        }
        with self.db.transaction() as conn:
            if self._update(conn, "node_events", values, {"run_id": run_id, "step": step, "node": node.value}) == 0:
                raise RecordNotFoundError("node event", (run_id, step, node.value))

    def record_error(self, error: RunError) -> WriteResult:
        with self.db.transaction() as conn:
            return self._insert_idempotent(conn, "run_errors", to_db_row(error), ("run_id", "step", "node"))

    def list_node_events(self, run_id: str) -> list[NodeEvent]:
        return [from_db_row(NodeEvent, r) for r in self._all(
            "SELECT * FROM node_events WHERE run_id = ? ORDER BY step, started_at, node", (run_id,))]

    def get_history(self, run_id: str) -> RunHistory:
        run_row = self._one("SELECT * FROM workflow_runs WHERE run_id = ?", (run_id,), "workflow run", run_id)
        disruption = self._maybe_one("SELECT * FROM disruptions WHERE run_id = ?", (run_id,))
        q = lambda sql: self._all(sql, (run_id,))  # noqa: E731
        return RunHistory(
            run=from_db_row(WorkflowRun, run_row),
            disruption=None if disruption is None else from_db_row(Disruption, disruption),
            node_events=[from_db_row(NodeEvent, r) for r in q(
                "SELECT * FROM node_events WHERE run_id = ? ORDER BY step, started_at, node")],
            errors=[from_db_row(RunError, r) for r in q("SELECT * FROM run_errors WHERE run_id = ? ORDER BY step")],
            budgets=[from_db_row(GenerationBudget, r) for r in q(
                "SELECT * FROM generation_budgets WHERE run_id = ? ORDER BY budget_seq")],
            attempts=[from_db_row(GenerationAttempt, r) for r in q(
                "SELECT * FROM generation_attempts WHERE run_id = ? ORDER BY budget_seq, attempt_in_budget")],
            decisions=[from_db_row(ManagerDecision, r) for r in q(
                "SELECT * FROM manager_decisions WHERE run_id = ? ORDER BY decision_seq")],
            review_cases=[from_db_row(ManualReviewCase, r) for r in q(
                "SELECT * FROM manual_review_cases WHERE run_id = ? ORDER BY review_seq")],
            consultations=[from_db_row(ReviewConsultation, r) for r in q(
                "SELECT * FROM review_consultations WHERE run_id = ? ORDER BY review_seq, consulted_at")],
        )
