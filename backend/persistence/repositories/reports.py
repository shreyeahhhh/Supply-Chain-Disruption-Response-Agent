"""Final evidence-linked reports (BRD §5.2 Reporting).

Note for T9: ``report_json`` must be deterministic for a given run (no wall-clock values
inside it; the generation time lives in ``created_at``). Otherwise a re-executed Reporting
node would produce a different payload and be rejected as a conflicting write.
"""

from __future__ import annotations

from models.domain import Report, from_db_row, to_db_row
from persistence.repositories._base import BaseRepository, WriteResult


class ReportRepository(BaseRepository):
    def save_report(self, report: Report) -> WriteResult:
        with self.db.transaction() as conn:
            return self._insert_idempotent(conn, "reports", to_db_row(report), ("run_id",))

    def get_report(self, run_id: str) -> Report:
        return from_db_row(Report, self._one("SELECT * FROM reports WHERE run_id = ?", (run_id,), "report", run_id))
