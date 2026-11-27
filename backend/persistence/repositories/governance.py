"""Governance records (migration 0005; docs/design/admin_and_expert.md): knowledge approvals, administration events,
runtime settings and user changes. Append-only except the users table, which is updated (never deleted) under
database rules that keep at least one active administrator."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from models.domain import User, from_db_row
from persistence.errors import ConstraintViolationError, RecordNotFoundError
from persistence.repositories._base import BaseRepository


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


class GovernanceRepository(BaseRepository):
    @contextmanager
    def _write(self):
        """A write transaction whose database-rule violations surface as ConstraintViolationError (HTTP 409)."""
        try:
            with self.db.transaction() as conn:
                yield conn
        except sqlite3.IntegrityError as exc:
            raise ConstraintViolationError(str(exc), sqlite_code=getattr(exc, "sqlite_errorname", None)) from exc

    # ---- knowledge approvals ----------------------------------------------------------------------------------------
    def knowledge_decisions(self) -> list[dict[str, Any]]:
        return self._all("SELECT * FROM knowledge_approvals ORDER BY decision_seq")

    def record_knowledge_decision(self, *, doc_id: str, version: int, decision: str, actor_id: str, reason: str,
                                  decided_at: datetime, approval_date: str | None = None,
                                  effective_date: str | None = None, pdf_sha256: str | None = None,
                                  index_build_id: str | None = None) -> dict[str, Any]:
        with self._write() as conn:
            cur = conn.execute(
                "INSERT INTO knowledge_approvals (doc_id, version, decision, actor_id, reason, approval_date, "
                "effective_date, pdf_sha256, index_build_id, decided_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (doc_id, version, decision, actor_id, reason, approval_date, effective_date, pdf_sha256,
                 index_build_id, decided_at.isoformat()))
            return dict(conn.execute("SELECT * FROM knowledge_approvals WHERE decision_seq = ?",
                                     (cur.lastrowid,)).fetchone())

    def set_document_status(self, doc_id: str, version: int, *, approval_status: str, approved_by: str | None,
                            effective_date: str | None = None) -> None:
        """Apply an approval decision to a registered document version (policy_sources)."""
        with self._write() as conn:
            if effective_date is None:
                n = conn.execute("UPDATE policy_sources SET approval_status = ?, approved_by = ? "
                                 "WHERE doc_id = ? AND version = ?", (approval_status, approved_by, doc_id, version)).rowcount
            else:
                n = conn.execute("UPDATE policy_sources SET approval_status = ?, approved_by = ?, effective_date = ? "
                                 "WHERE doc_id = ? AND version = ?",
                                 (approval_status, approved_by, effective_date, doc_id, version)).rowcount
            if n != 1:
                raise RecordNotFoundError("policy source", (doc_id, version))

    def document_row(self, doc_id: str, version: int) -> dict[str, Any] | None:
        return self._maybe_one("SELECT * FROM policy_sources WHERE doc_id = ? AND version = ?", (doc_id, version))

    # ---- users -------------------------------------------------------------------------------------------------------
    def create_user(self, user: User, *, actor_id: str, reason: str, at: datetime) -> None:
        with self._write() as conn:
            conn.execute("INSERT INTO users (user_id, display_name, role, active) VALUES (?,?,?,1)",
                         (user.user_id, user.display_name, user.role.value))
            self._event(conn, actor_id, "user_created", user.user_id, None,
                        {"display_name": user.display_name, "role": user.role.value, "active": True}, reason, at)

    def update_user(self, user_id: str, *, role: str | None, active: bool | None, display_name: str | None,
                    actor_id: str, reason: str, at: datetime) -> User:
        with self._write() as conn:
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
            if row is None:
                raise RecordNotFoundError("user", user_id)
            before = {"display_name": row["display_name"], "role": row["role"], "active": bool(row["active"])}
            after = {"display_name": display_name if display_name is not None else row["display_name"],
                     "role": role if role is not None else row["role"],
                     "active": active if active is not None else bool(row["active"])}
            conn.execute("UPDATE users SET display_name = ?, role = ?, active = ? WHERE user_id = ?",
                         (after["display_name"], after["role"], 1 if after["active"] else 0, user_id))
            self._event(conn, actor_id, "user_updated", user_id, before, after, reason, at)
            return from_db_row(User, dict(conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()))

    # ---- settings ----------------------------------------------------------------------------------------------------
    def latest_settings(self) -> dict[str, Any] | None:
        row = self._maybe_one("SELECT * FROM runtime_settings ORDER BY version DESC LIMIT 1", ())
        return None if row is None else {**row, "values": json.loads(row["values_json"])}

    def settings_history(self) -> list[dict[str, Any]]:
        return [{**r, "values": json.loads(r["values_json"])}
                for r in self._all("SELECT * FROM runtime_settings ORDER BY version DESC")]

    def save_settings(self, values: dict[str, Any], *, before: dict[str, Any], actor_id: str, reason: str,
                      at: datetime) -> int:
        with self._write() as conn:
            version = conn.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM runtime_settings").fetchone()[0]
            conn.execute("INSERT INTO runtime_settings (version, values_json, changed_by, reason, created_at) "
                         "VALUES (?,?,?,?,?)", (version, _json(values), actor_id, reason, at.isoformat()))
            self._event(conn, actor_id, "settings_changed", f"settings v{version}", before, values, reason, at)
            return int(version)

    # ---- events ------------------------------------------------------------------------------------------------------
    def admin_events(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = self._all("SELECT * FROM admin_events ORDER BY event_seq DESC LIMIT ?", (limit,))
        return [{**r, "before": None if r["before_json"] is None else json.loads(r["before_json"]),
                 "after": json.loads(r["after_json"])} for r in rows]

    @staticmethod
    def _event(conn, actor_id: str, action: str, target: str, before: Any, after: Any, reason: str, at: datetime) -> None:
        conn.execute("INSERT INTO admin_events (actor_id, action, target, before_json, after_json, reason, created_at) "
                     "VALUES (?,?,?,?,?,?,?)",
                     (actor_id, action, target, None if before is None else _json(before), _json(after), reason,
                      at.isoformat()))
