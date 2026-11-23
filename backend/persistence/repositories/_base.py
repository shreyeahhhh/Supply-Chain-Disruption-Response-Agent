"""Shared helpers: parameterised statements and idempotent inserts.

Idempotent insert contract (plan §6.1):
* ``INSERT ... ON CONFLICT DO NOTHING`` keyed by the table's stable key.
* If nothing was inserted, the existing row is read back and compared with the new row,
  ignoring wall-clock columns (a node that re-executes after an interrupt produces a new
  timestamp but must still be recognised as the same write).
  - identical -> ``WriteResult.ALREADY_PRESENT`` (no-op)
  - different -> ``ConflictingWriteError``
* If a trigger rejects the statement, the same comparison decides between
  ``ConflictingWriteError`` (key exists with other content) and ``ConstraintViolationError``.

Table and column names are never taken from user input: they come from constants in the
repository modules. All values are bound parameters.
"""

from __future__ import annotations

import re
import sqlite3
from enum import StrEnum
from typing import Any

from persistence.database import Database
from persistence.errors import ConflictingWriteError, ConstraintViolationError, RecordNotFoundError

_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")

# Wall-clock columns ignored when deciding whether a replayed write is identical.
VOLATILE_COLUMNS = frozenset(
    {"created_at", "updated_at", "received_at", "started_at", "finished_at", "granted_at", "opened_at",
     "decided_at", "selected_at", "evaluated_at", "assessed_at", "validated_at", "consulted_at",
     "registered_at", "built_at", "resolved_at"}
)


class WriteResult(StrEnum):
    INSERTED = "inserted"
    ALREADY_PRESENT = "already_present"


def _ident(name: str) -> str:
    if not _IDENT.match(name):
        raise ValueError(f"unsafe SQL identifier: {name!r}")
    return name


class BaseRepository:
    def __init__(self, db: Database):
        self.db = db

    # ---- reads ------------------------------------------------------------------
    def _one(self, sql: str, params: tuple, entity: str, key: object) -> dict[str, Any]:
        with self.db.read() as conn:
            row = conn.execute(sql, params).fetchone()
        if row is None:
            raise RecordNotFoundError(entity, key)
        return dict(row)

    def _maybe_one(self, sql: str, params: tuple) -> dict[str, Any] | None:
        with self.db.read() as conn:
            row = conn.execute(sql, params).fetchone()
        return None if row is None else dict(row)

    def _all(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        with self.db.read() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    # ---- writes (call inside db.transaction()) -------------------------------------
    @staticmethod
    def _insert_idempotent(
        conn: sqlite3.Connection,
        table: str,
        row: dict[str, Any],
        key: tuple[str, ...],
        *,
        compare_exclude: frozenset[str] = VOLATILE_COLUMNS,
    ) -> WriteResult:
        table = _ident(table)
        cols = [_ident(c) for c in row]
        sql = (
            f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)}) "
            "ON CONFLICT DO NOTHING"
        )
        try:
            cursor = conn.execute(sql, tuple(row[c] for c in cols))
        except sqlite3.IntegrityError as exc:
            existing = BaseRepository._existing(conn, table, row, key)
            if existing is not None and BaseRepository._differs(existing, row, compare_exclude):
                raise ConflictingWriteError(
                    f"{table} {tuple(row[k] for k in key)} already exists with different content",
                    sqlite_code=getattr(exc, "sqlite_errorname", None),
                ) from exc
            raise ConstraintViolationError(str(exc), sqlite_code=getattr(exc, "sqlite_errorname", None)) from exc
        if cursor.rowcount == 1:
            return WriteResult.INSERTED
        existing = BaseRepository._existing(conn, table, row, key)
        if existing is None:
            # Conflict on a UNIQUE constraint other than the stable key.
            raise ConflictingWriteError(f"{table}: conflicts with an existing record on another unique key")
        if BaseRepository._differs(existing, row, compare_exclude):
            raise ConflictingWriteError(f"{table} {tuple(row[k] for k in key)} already exists with different content")
        return WriteResult.ALREADY_PRESENT

    @staticmethod
    def _existing(conn: sqlite3.Connection, table: str, row: dict, key: tuple[str, ...]) -> dict | None:
        where = " AND ".join(f"{_ident(k)} = ?" for k in key)
        found = conn.execute(f"SELECT * FROM {_ident(table)} WHERE {where}", tuple(row[k] for k in key)).fetchone()
        return None if found is None else dict(found)

    @staticmethod
    def _differs(existing: dict, row: dict, exclude: frozenset[str]) -> bool:
        return any(existing.get(c) != v for c, v in row.items() if c not in exclude)

    @staticmethod
    def _update(conn: sqlite3.Connection, table: str, values: dict[str, Any], where: dict[str, Any]) -> int:
        sets = ", ".join(f"{_ident(c)} = ?" for c in values)
        cond = " AND ".join(f"{_ident(c)} = ?" for c in where)
        cursor = conn.execute(
            f"UPDATE {_ident(table)} SET {sets} WHERE {cond}", (*values.values(), *where.values())
        )
        return cursor.rowcount
