"""Generation budgets and attempts (decision D2, plan §10)."""

from __future__ import annotations

import json
from typing import Any

from models.domain import GenerationAttempt, GenerationBudget, from_db_row, to_db_row
from models.enums import GenerationOutcome
from persistence.errors import ConflictingWriteError, RecordNotFoundError
from persistence.repositories._base import BaseRepository, WriteResult

_METRIC_FIELDS = frozenset(
    {"llm_latency_ms", "prompt_tokens", "completion_tokens", "rate_limit_429_count", "rate_limit_wait_ms",
     "rate_limit_headers", "evidence_chunk_count"}
)


class GenerationRepository(BaseRepository):
    def grant_budget(self, budget: GenerationBudget) -> WriteResult:
        with self.db.transaction() as conn:
            return self._insert_idempotent(conn, "generation_budgets", to_db_row(budget), ("run_id", "budget_seq"))

    def start_attempt(self, attempt: GenerationAttempt) -> WriteResult:
        if attempt.outcome is not None:
            raise ValueError("an attempt starts without an outcome")
        with self.db.transaction() as conn:
            return self._insert_idempotent(conn, "generation_attempts", to_db_row(attempt),
                                           ("run_id", "budget_seq", "attempt_in_budget"))

    def record_attempt_outcome(
        self, run_id: str, budget_seq: int, attempt_in_budget: int, outcome: GenerationOutcome, **metrics: Any
    ) -> bool:
        """Record the outcome once. Returns False for an identical replay; conflicting outcome raises."""
        unknown = set(metrics) - _METRIC_FIELDS
        if unknown:
            raise ValueError(f"unknown attempt metrics: {sorted(unknown)}")
        key = {"run_id": run_id, "budget_seq": budget_seq, "attempt_in_budget": attempt_in_budget}
        values: dict[str, Any] = {"outcome": outcome.value}
        for name, value in metrics.items():
            if name == "rate_limit_headers":
                values["rate_limit_headers_json"] = None if value is None else json.dumps(value, sort_keys=True)
            else:
                values[name] = value
        with self.db.transaction() as conn:
            row = conn.execute("SELECT outcome FROM generation_attempts WHERE run_id = ? AND budget_seq = ? "
                               "AND attempt_in_budget = ?", tuple(key.values())).fetchone()
            if row is None:
                raise RecordNotFoundError("generation attempt", tuple(key.values()))
            if row["outcome"] is not None:
                if row["outcome"] == outcome.value:
                    return False
                raise ConflictingWriteError(
                    f"attempt {tuple(key.values())} already recorded outcome {row['outcome']!r}")
            self._update(conn, "generation_attempts", values, key)
        return True

    def list_budgets(self, run_id: str) -> list[GenerationBudget]:
        return [from_db_row(GenerationBudget, r) for r in self._all(
            "SELECT * FROM generation_budgets WHERE run_id = ? ORDER BY budget_seq", (run_id,))]

    def list_attempts(self, run_id: str) -> list[GenerationAttempt]:
        return [from_db_row(GenerationAttempt, r) for r in self._all(
            "SELECT * FROM generation_attempts WHERE run_id = ? ORDER BY budget_seq, attempt_in_budget", (run_id,))]
