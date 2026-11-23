"""Manager decisions, manual-review cases, Domain Expert consultations and the selected
scenario (BRD §9 ManagerDecision).

Approval-path guarantees (decision 3): there is no method that marks a scenario selected
on its own. ``record_approval`` writes the decision and, only for ``approve``, the
selection in the same transaction; ``request_changes`` and ``reject`` never create a
selection. The database independently rejects a selection without an approve decision
for a feasible scenario of the current run and attempt.
"""

from __future__ import annotations

from datetime import datetime

from models.domain import (
    GenerationBudget,
    ManagerDecision,
    ManualReviewCase,
    ReviewConsultation,
    ScenarioSelection,
    from_db_row,
    to_db_row,
)
from models.enums import ApprovalDecision, BudgetGrant, DecisionKind, ManualReviewAction, ManualReviewStatus
from persistence.errors import ConflictingWriteError, RecordNotFoundError
from persistence.repositories._base import BaseRepository, WriteResult

_DECISION_KEY = ("run_id", "decision_seq")


class DecisionRepository(BaseRepository):
    # ---- approval path ------------------------------------------------------------------
    def record_approval(self, decision: ManagerDecision) -> WriteResult:
        """Record an approval-kind decision; for ``approve`` also the selection (atomically)."""
        if decision.kind != DecisionKind.APPROVAL:
            raise ValueError("record_approval only accepts approval decisions")
        with self.db.transaction() as conn:
            result = self._insert_decision(conn, decision)
            if decision.decision == ApprovalDecision.APPROVE:
                selection = ScenarioSelection(run_id=decision.run_id, scenario_id=decision.scenario_id,
                                              approval_decision_seq=decision.decision_seq,
                                              selected_at=decision.decided_at)
                self._insert_idempotent(conn, "scenario_selections", to_db_row(selection), ("run_id",))
        return result

    # ---- manual review path ---------------------------------------------------------------
    def open_review_case(self, case: ManualReviewCase) -> WriteResult:
        if case.status != ManualReviewStatus.OPEN:
            raise ValueError("review cases are opened in status 'open'")
        with self.db.transaction() as conn:
            return self._insert_idempotent(conn, "manual_review_cases", to_db_row(case), ("run_id", "review_seq"))

    def record_consultation(self, consultation: ReviewConsultation) -> WriteResult:
        with self.db.transaction() as conn:
            return self._insert_idempotent(conn, "review_consultations", to_db_row(consultation),
                                           ("run_id", "review_seq", "consulted_user_id"))

    def record_manual_review_outcome(
        self, decision: ManagerDecision, *, resolved_at: datetime, new_budget: GenerationBudget | None = None
    ) -> WriteResult:
        """Decision + case resolution (+ fresh generation budget for a retry), in one transaction."""
        if decision.kind != DecisionKind.MANUAL_REVIEW:
            raise ValueError("record_manual_review_outcome only accepts manual-review decisions")
        grants = decision.decision in (ManualReviewAction.RETRY_RETRIEVAL, ManualReviewAction.REGENERATE)
        if grants != (new_budget is not None):
            raise ValueError("retry decisions must grant exactly one new budget; close/escalate grant none")
        if new_budget is not None and (new_budget.granted_by != BudgetGrant.MANUAL_REVIEW_RETRY
                                       or new_budget.granted_by_decision_seq != decision.decision_seq):
            raise ValueError("the new budget must reference this decision")
        with self.db.transaction() as conn:
            result = self._insert_decision(conn, decision)
            case = conn.execute("SELECT status, outcome_decision_seq FROM manual_review_cases "
                                "WHERE run_id = ? AND review_seq = ?", (decision.run_id, decision.review_seq)).fetchone()
            if case is None:
                raise RecordNotFoundError("manual review case", (decision.run_id, decision.review_seq))
            if case["status"] == ManualReviewStatus.OPEN.value:
                self._update(conn, "manual_review_cases",
                             {"status": ManualReviewStatus.RESOLVED.value,
                              "outcome_decision_seq": decision.decision_seq, "resolved_at": resolved_at.isoformat()},
                             {"run_id": decision.run_id, "review_seq": decision.review_seq, "status": "open"})
            elif case["outcome_decision_seq"] != decision.decision_seq:
                raise ConflictingWriteError("review case was resolved by a different decision")
            if new_budget is not None:
                self._insert_idempotent(conn, "generation_budgets", to_db_row(new_budget), ("run_id", "budget_seq"))
        return result

    # ---- reads ---------------------------------------------------------------------------------
    def list_decisions(self, run_id: str) -> list[ManagerDecision]:
        return [from_db_row(ManagerDecision, r) for r in self._all(
            "SELECT * FROM manager_decisions WHERE run_id = ? ORDER BY decision_seq", (run_id,))]

    def get_decision_by_interrupt(self, run_id: str, interrupt_id: str) -> ManagerDecision | None:
        row = self._maybe_one("SELECT * FROM manager_decisions WHERE run_id = ? AND interrupt_id = ?",
                              (run_id, interrupt_id))
        return None if row is None else from_db_row(ManagerDecision, row)

    def next_decision_seq(self, run_id: str) -> int:
        row = self._maybe_one("SELECT COALESCE(MAX(decision_seq), 0) + 1 AS n FROM manager_decisions WHERE run_id = ?",
                              (run_id,))
        return int(row["n"])

    def get_open_review_case(self, run_id: str) -> ManualReviewCase | None:
        row = self._maybe_one("SELECT * FROM manual_review_cases WHERE run_id = ? AND status = 'open'", (run_id,))
        return None if row is None else from_db_row(ManualReviewCase, row)

    def list_review_cases(self, run_id: str) -> list[ManualReviewCase]:
        return [from_db_row(ManualReviewCase, r) for r in self._all(
            "SELECT * FROM manual_review_cases WHERE run_id = ? ORDER BY review_seq", (run_id,))]

    def list_consultations(self, run_id: str) -> list[ReviewConsultation]:
        return [from_db_row(ReviewConsultation, r) for r in self._all(
            "SELECT * FROM review_consultations WHERE run_id = ? ORDER BY review_seq, consulted_at", (run_id,))]

    def get_selection(self, run_id: str) -> ScenarioSelection | None:
        row = self._maybe_one("SELECT * FROM scenario_selections WHERE run_id = ?", (run_id,))
        return None if row is None else from_db_row(ScenarioSelection, row)

    # ---- internal --------------------------------------------------------------------------------
    def _insert_decision(self, conn, decision: ManagerDecision) -> WriteResult:
        """Idempotent on (run_id, interrupt_id): an identical replay is a no-op, a different one conflicts."""
        existing = conn.execute("SELECT * FROM manager_decisions WHERE run_id = ? AND interrupt_id = ?",
                                (decision.run_id, decision.interrupt_id)).fetchone()
        row = to_db_row(decision)
        if existing is not None:
            if self._differs(dict(existing), row, frozenset({"decided_at"})):
                raise ConflictingWriteError(f"decision for interrupt {decision.interrupt_id!r} differs from the "
                                            "one already recorded")
            return WriteResult.ALREADY_PRESENT
        return self._insert_idempotent(conn, "manager_decisions", row, _DECISION_KEY,
                                       compare_exclude=frozenset({"decided_at"}))
