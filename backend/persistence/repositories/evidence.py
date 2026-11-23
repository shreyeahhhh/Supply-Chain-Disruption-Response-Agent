"""Retrieved evidence and per-query assessments (BRD §9 RetrievedEvidence)."""

from __future__ import annotations

from collections.abc import Iterable

from models.domain import EvidenceAssessment, RetrievedEvidence, from_db_row, to_db_row
from persistence.repositories._base import BaseRepository


class EvidenceRepository(BaseRepository):
    def record_retrieval(
        self, evidence: Iterable[RetrievedEvidence], assessments: Iterable[EvidenceAssessment]
    ) -> None:
        """Store one retrieval round atomically (all chunks and all query assessments, or nothing)."""
        with self.db.transaction() as conn:
            for item in evidence:
                self._insert_idempotent(conn, "retrieved_evidence", to_db_row(item),
                                        ("run_id", "retrieval_round", "query_id", "rank"))
            for assessment in assessments:
                self._insert_idempotent(conn, "evidence_assessments", to_db_row(assessment),
                                        ("run_id", "retrieval_round", "query_id"))

    def list_evidence(self, run_id: str, retrieval_round: int | None = None) -> list[RetrievedEvidence]:
        if retrieval_round is None:
            rows = self._all("SELECT * FROM retrieved_evidence WHERE run_id = ? "
                             "ORDER BY retrieval_round, query_id, rank", (run_id,))
        else:
            rows = self._all("SELECT * FROM retrieved_evidence WHERE run_id = ? AND retrieval_round = ? "
                             "ORDER BY query_id, rank", (run_id, retrieval_round))
        return [from_db_row(RetrievedEvidence, r) for r in rows]

    def list_assessments(self, run_id: str, retrieval_round: int) -> list[EvidenceAssessment]:
        rows = self._all("SELECT * FROM evidence_assessments WHERE run_id = ? AND retrieval_round = ? "
                         "ORDER BY query_id", (run_id, retrieval_round))
        return [from_db_row(EvidenceAssessment, r) for r in rows]

    def latest_retrieval_round(self, run_id: str) -> int:
        row = self._maybe_one("SELECT MAX(retrieval_round) AS r FROM evidence_assessments WHERE run_id = ?", (run_id,))
        return int(row["r"]) if row and row["r"] is not None else 0
