"""Workflow runs and their disruption signals (BRD §9 Disruption, WorkflowRun).

A submitted disruption (``case_id``) may have many runs (decision 2): every run has its
own ``run_id``, its own copy of the validated signal and its own audit history.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from models.domain import Disruption, GenerationBudget, WorkflowRun, from_db_row, to_db_row
from models.enums import ALLOWED_STATUS_TRANSITIONS, BudgetGrant, NodeName, WorkflowStatus
from persistence.errors import RecordNotFoundError, StateConflictError
from persistence.repositories._base import BaseRepository, WriteResult

# Counters a node may advance; identity, limits and config are fixed at creation.
_PROGRESS_FIELDS = frozenset(
    {"current_node", "budget_seq", "attempt_in_budget", "total_generation_attempts", "manual_review_retries_used",
     "index_build_id"}
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class RunRepository(BaseRepository):
    # ---- writes ------------------------------------------------------------------------
    def create_run(self, run: WorkflowRun) -> WriteResult:
        """Insert the run and its initial generation budget in one transaction."""
        if run.status != WorkflowStatus.IN_PROGRESS:
            raise ValueError("new runs start in_progress")
        budget = GenerationBudget(run_id=run.run_id, budget_seq=1, max_attempts=run.max_scenario_attempts,
                                  granted_by=BudgetGrant.INITIAL, granted_at=run.created_at)
        with self.db.transaction() as conn:
            result = self._insert_idempotent(conn, "workflow_runs", to_db_row(run), ("run_id",))
            self._insert_idempotent(conn, "generation_budgets", to_db_row(budget), ("run_id", "budget_seq"))
        return result

    # ---- case-reference claims (duplicate-submission protection, migration 0003) ----------------
    BLOCKING_STATUSES = (WorkflowStatus.IN_PROGRESS, WorkflowStatus.AWAITING_APPROVAL, WorkflowStatus.MANUAL_REVIEW,
                         WorkflowStatus.COMPLETED)

    def blocking_run_for_case(self, case_id: str) -> tuple[str, str] | None:
        """The run (run_id, status) that currently holds this case reference, if any: an earlier claim or a recorded
        disruption whose run is in_progress, awaiting_approval, manual_review or completed."""
        statuses = tuple(s.value for s in self.BLOCKING_STATUSES)
        marks = ",".join("?" * len(statuses))
        row = self._maybe_one(
            f"SELECT r.run_id, r.status FROM case_reference_claims c JOIN workflow_runs r ON r.run_id = c.run_id "
            f"WHERE c.case_id = ? AND r.status IN ({marks})", (case_id, *statuses))
        if row is None:
            row = self._maybe_one(
                f"SELECT r.run_id, r.status FROM disruptions d JOIN workflow_runs r ON r.run_id = d.run_id "
                f"WHERE d.case_id = ? AND r.status IN ({marks}) ORDER BY r.created_at DESC LIMIT 1",
                (case_id, *statuses))
        return (row["run_id"], row["status"]) if row else None

    def create_run_claiming_case(self, run: WorkflowRun, case_id: str) -> tuple[str, str] | None:
        """Atomically: refuse if the case reference is held by a blocking run (returns that run), otherwise create
        the run and claim the reference for it. One BEGIN IMMEDIATE transaction, so concurrent submissions of the
        same reference are serialised; the migration-0003 triggers enforce the same rule in the database."""
        with self.db.transaction() as conn:
            holder = self.blocking_run_for_case(case_id)
            if holder is not None:
                return holder
            self.create_run(run)
            conn.execute(
                "INSERT INTO case_reference_claims (case_id, run_id, claimed_at) VALUES (?, ?, ?) "
                "ON CONFLICT (case_id) DO UPDATE SET run_id = excluded.run_id, claimed_at = excluded.claimed_at",
                (case_id, run.run_id, run.created_at.astimezone(timezone.utc).isoformat()))
        return None

    def record_disruption(self, disruption: Disruption) -> WriteResult:
        with self.db.transaction() as conn:
            return self._insert_idempotent(conn, "disruptions", to_db_row(disruption), ("run_id",))

    def transition_status(
        self,
        run_id: str,
        to_status: WorkflowStatus,
        *,
        expected_from: WorkflowStatus | None = None,
        current_node: NodeName | None = None,
    ) -> bool:
        """Move the run to ``to_status``. Returns False if it is already there (idempotent replay).

        ``expected_from`` adds an optimistic check: if the run is in another state,
        ``StateConflictError`` is raised. The database still enforces the full state machine
        and its preconditions (``ConstraintViolationError`` on violation).
        """
        with self.db.transaction() as conn:
            row = conn.execute("SELECT status FROM workflow_runs WHERE run_id = ?", (run_id,)).fetchone()
            if row is None:
                raise RecordNotFoundError("workflow run", run_id)
            current = WorkflowStatus(row["status"])
            if current == to_status:
                if current_node is not None:
                    self._update(conn, "workflow_runs", {"current_node": current_node.value, "updated_at": _now()},
                                 {"run_id": run_id})
                return False
            if expected_from is not None and current != expected_from:
                raise StateConflictError(f"run {run_id} is {current.value}, expected {expected_from.value}")
            if to_status not in ALLOWED_STATUS_TRANSITIONS[current]:
                # Fail fast with a clear type; the DB trigger would reject it too.
                raise StateConflictError(f"transition {current.value} -> {to_status.value} is not allowed")
            values: dict[str, Any] = {"status": to_status.value, "updated_at": _now()}
            if current_node is not None:
                values["current_node"] = current_node.value
            self._update(conn, "workflow_runs", values, {"run_id": run_id, "status": current.value})
        return True

    def update_progress(self, run_id: str, **fields: Any) -> None:
        unknown = set(fields) - _PROGRESS_FIELDS
        if unknown:
            raise ValueError(f"fields not updatable through update_progress: {sorted(unknown)}")
        values = {k: (v.value if isinstance(v, NodeName) else v) for k, v in fields.items()}
        values["updated_at"] = _now()
        with self.db.transaction() as conn:
            if self._update(conn, "workflow_runs", values, {"run_id": run_id}) == 0:
                raise RecordNotFoundError("workflow run", run_id)

    # ---- reads -------------------------------------------------------------------------
    def get_run(self, run_id: str) -> WorkflowRun:
        return from_db_row(WorkflowRun, self._one("SELECT * FROM workflow_runs WHERE run_id = ?", (run_id,),
                                                  "workflow run", run_id))

    def get_disruption(self, run_id: str) -> Disruption:
        return from_db_row(Disruption, self._one("SELECT * FROM disruptions WHERE run_id = ?", (run_id,),
                                                 "disruption", run_id))

    def list_runs(self, *, status: WorkflowStatus | None = None, limit: int = 100) -> list[WorkflowRun]:
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        if status is None:
            rows = self._all("SELECT * FROM workflow_runs ORDER BY created_at DESC, run_id LIMIT ?", (limit,))
        else:
            rows = self._all("SELECT * FROM workflow_runs WHERE status = ? ORDER BY created_at DESC, run_id LIMIT ?",
                             (status.value, limit))
        return [from_db_row(WorkflowRun, r) for r in rows]

    def list_runs_for_case(self, case_id: str) -> list[WorkflowRun]:
        rows = self._all(
            "SELECT r.* FROM workflow_runs r JOIN disruptions d ON d.run_id = r.run_id "
            "WHERE d.case_id = ? ORDER BY r.created_at, r.run_id", (case_id,))
        return [from_db_row(WorkflowRun, r) for r in rows]
