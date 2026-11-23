"""Scenarios, actions, validation results and comparisons (BRD §9 ResponseScenario,
ConstraintResult). Feasibility is derived here from the recorded results; selection is
NOT stored here (see DecisionRepository.record_approval)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime

from models.domain import (
    Comparison,
    ConstraintResult,
    EvidenceCheck,
    ResponseScenario,
    ScenarioAction,
    derive_validation_status,
    from_db_row,
    to_db_row,
)
from models.enums import ScenarioValidationStatus
from persistence.errors import ConflictingWriteError, RecordNotFoundError
from persistence.repositories._base import VOLATILE_COLUMNS, BaseRepository, WriteResult


class ScenarioRepository(BaseRepository):
    # ---- writes ---------------------------------------------------------------------------
    def add_scenarios(
        self,
        scenarios: Sequence[ResponseScenario],
        cited_chunks: Mapping[str, Iterable[str]] | None = None,
    ) -> list[WriteResult]:
        """Insert scenarios (pending) with their actions and cited chunks, all or nothing.

        ``cited_chunks`` maps scenario_id -> chunk ids it cites; defaults to the union of the
        actions' evidence refs.
        """
        results: list[WriteResult] = []
        with self.db.transaction() as conn:
            for scenario in scenarios:
                if scenario.validation_status != ScenarioValidationStatus.PENDING:
                    raise ValueError("scenarios are stored as pending; use record_validation afterwards")
                # Validation columns are owned by record_validation, so a generation replay that
                # arrives after validation is still recognised as the same scenario.
                results.append(self._insert_idempotent(
                    conn, "response_scenarios", to_db_row(scenario, exclude=("actions",)), ("scenario_id",),
                    compare_exclude=VOLATILE_COLUMNS | {"validation_status", "evidence_supported"}))
                for action in scenario.actions:
                    self._insert_idempotent(conn, "scenario_actions",
                                            to_db_row(action, extra={"scenario_id": scenario.scenario_id}),
                                            ("scenario_id", "action_idx"))
                chunks = (cited_chunks or {}).get(scenario.scenario_id)
                if chunks is None:
                    chunks = [ref for a in scenario.actions for ref in a.evidence_refs]
                for chunk_id in dict.fromkeys(chunks):
                    self._insert_idempotent(conn, "scenario_evidence",
                                            {"scenario_id": scenario.scenario_id, "chunk_id": chunk_id},
                                            ("scenario_id", "chunk_id"))
        return results

    def record_validation(
        self,
        scenario_id: str,
        results: Sequence[ConstraintResult],
        evidence_checks: Sequence[EvidenceCheck],
        *,
        evidence_supported: bool,
        validated_at: datetime,
    ) -> ScenarioValidationStatus:
        """Store the four check results and evidence checks and set the derived status, atomically.

        The status is derived (never passed in): feasible only if all four checks pass and the
        scenario is evidence-supported. A replay with the same outcome is a no-op; a different
        outcome raises ``ConflictingWriteError``.
        """
        if any(r.scenario_id != scenario_id for r in results) or any(
                c.scenario_id != scenario_id for c in evidence_checks):
            raise ValueError("all results must belong to the scenario being validated")
        if evidence_supported and any(not c.passed for c in evidence_checks):
            raise ValueError("evidence_supported contradicts a failed evidence check")
        status = derive_validation_status(results, evidence_supported)
        with self.db.transaction() as conn:
            row = conn.execute("SELECT validation_status, evidence_supported FROM response_scenarios "
                               "WHERE scenario_id = ?", (scenario_id,)).fetchone()
            if row is None:
                raise RecordNotFoundError("scenario", scenario_id)
            if row["validation_status"] != ScenarioValidationStatus.PENDING.value:
                if row["validation_status"] == status.value and row["evidence_supported"] == int(evidence_supported):
                    return status  # identical replay
                raise ConflictingWriteError(f"scenario {scenario_id} was already validated as "
                                            f"{row['validation_status']!r}")
            for result in results:
                self._insert_idempotent(conn, "constraint_results", to_db_row(result), ("scenario_id", "check_name"))
            for check in evidence_checks:
                self._insert_idempotent(conn, "evidence_checks", to_db_row(check),
                                        ("scenario_id", "claim_ref", "required_tag"))
            self._update(conn, "response_scenarios",
                         {"validation_status": status.value, "evidence_supported": int(evidence_supported),
                          "validated_at": validated_at.isoformat()},
                         {"scenario_id": scenario_id, "validation_status": ScenarioValidationStatus.PENDING.value})
        return status

    def record_comparison(self, comparison: Comparison) -> WriteResult:
        with self.db.transaction() as conn:
            return self._insert_idempotent(conn, "comparisons", to_db_row(comparison),
                                           ("run_id", "budget_seq", "attempt_in_budget"))

    # ---- reads ------------------------------------------------------------------------------
    def get_scenario(self, scenario_id: str) -> ResponseScenario:
        row = self._one("SELECT * FROM response_scenarios WHERE scenario_id = ?", (scenario_id,), "scenario",
                        scenario_id)
        return self._hydrate(row)

    def list_scenarios(self, run_id: str, budget_seq: int, attempt_in_budget: int) -> list[ResponseScenario]:
        rows = self._all("SELECT * FROM response_scenarios WHERE run_id = ? AND budget_seq = ? AND attempt_in_budget = ? "
                         "ORDER BY idx", (run_id, budget_seq, attempt_in_budget))
        return [self._hydrate(r) for r in rows]

    def feasible_scenario_ids(self, run_id: str, budget_seq: int, attempt_in_budget: int) -> list[str]:
        rows = self._all("SELECT scenario_id FROM response_scenarios WHERE run_id = ? AND budget_seq = ? "
                         "AND attempt_in_budget = ? AND validation_status = 'feasible' ORDER BY idx",
                         (run_id, budget_seq, attempt_in_budget))
        return [r["scenario_id"] for r in rows]

    def list_constraint_results(self, scenario_id: str) -> list[ConstraintResult]:
        return [from_db_row(ConstraintResult, r) for r in self._all(
            "SELECT * FROM constraint_results WHERE scenario_id = ? ORDER BY check_name", (scenario_id,))]

    def list_evidence_checks(self, scenario_id: str) -> list[EvidenceCheck]:
        return [from_db_row(EvidenceCheck, r) for r in self._all(
            "SELECT * FROM evidence_checks WHERE scenario_id = ? ORDER BY claim_ref, required_tag", (scenario_id,))]

    def list_cited_chunks(self, scenario_id: str) -> list[str]:
        return [r["chunk_id"] for r in self._all(
            "SELECT chunk_id FROM scenario_evidence WHERE scenario_id = ? ORDER BY chunk_id", (scenario_id,))]

    def get_comparison(self, run_id: str, budget_seq: int, attempt_in_budget: int) -> Comparison:
        row = self._one("SELECT * FROM comparisons WHERE run_id = ? AND budget_seq = ? AND attempt_in_budget = ?",
                        (run_id, budget_seq, attempt_in_budget), "comparison", (run_id, budget_seq, attempt_in_budget))
        return from_db_row(Comparison, row)

    def _hydrate(self, row: dict) -> ResponseScenario:
        actions = tuple(from_db_row(ScenarioAction, r) for r in self._all(
            "SELECT * FROM scenario_actions WHERE scenario_id = ? ORDER BY action_idx", (row["scenario_id"],)))
        return from_db_row(ResponseScenario, row, extra={"actions": actions})
