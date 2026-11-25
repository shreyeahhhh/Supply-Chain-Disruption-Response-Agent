"""Recovery Advisor analyses (migration 0004; docs/design/recovery_advisor.md §6). Append-only.

An analysis is advisory: this repository writes only ``recovery_analyses`` and never touches runs, scenarios,
decisions, selections or review cases. The database trigger allows an insert only on an open review case whose
reason is ``insufficient_feasible_scenarios`` and only for an active supply-chain manager.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from persistence.repositories._base import BaseRepository


def _decode(row: dict[str, Any]) -> dict[str, Any]:
    return {"run_id": row["run_id"], "review_seq": row["review_seq"], "analysis_seq": row["analysis_seq"],
            "requested_by": row["requested_by"], "options": json.loads(row["options_json"]),
            "assessment": None if row["assessment_json"] is None else json.loads(row["assessment_json"]),
            "assessment_status": row["assessment_status"], "llm_model": row["llm_model"],
            "index_build_id": row["index_build_id"], "created_at": row["created_at"]}


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


class RecoveryRepository(BaseRepository):
    def record_analysis(self, *, run_id: str, review_seq: int, requested_by: str, options: dict,
                        assessment: dict | None, assessment_status: str, llm_model: str | None,
                        index_build_id: str | None, created_at: datetime) -> dict[str, Any]:
        """Insert the next analysis for this review case (numbered inside the same write transaction)."""
        with self.db.transaction() as conn:
            seq = conn.execute("SELECT COALESCE(MAX(analysis_seq), 0) + 1 FROM recovery_analyses "
                               "WHERE run_id = ? AND review_seq = ?", (run_id, review_seq)).fetchone()[0]
            row = {"run_id": run_id, "review_seq": review_seq, "analysis_seq": int(seq), "requested_by": requested_by,
                   "options_json": _json(options), "assessment_json": None if assessment is None else _json(assessment),
                   "assessment_status": assessment_status, "llm_model": llm_model, "index_build_id": index_build_id,
                   "created_at": created_at.isoformat()}
            self._insert_idempotent(conn, "recovery_analyses", row, ("run_id", "review_seq", "analysis_seq"))
        return _decode(row)

    def list_for_run(self, run_id: str) -> list[dict[str, Any]]:
        """Newest first."""
        return [_decode(r) for r in self._all(
            "SELECT * FROM recovery_analyses WHERE run_id = ? ORDER BY review_seq DESC, analysis_seq DESC", (run_id,))]

    def latest(self, run_id: str, review_seq: int) -> dict[str, Any] | None:
        row = self._maybe_one("SELECT * FROM recovery_analyses WHERE run_id = ? AND review_seq = ? "
                              "ORDER BY analysis_seq DESC LIMIT 1", (run_id, review_seq))
        return None if row is None else _decode(row)
