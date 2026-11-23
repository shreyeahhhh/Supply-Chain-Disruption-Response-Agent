"""Database handle with explicit transaction control and error translation.

* One SQLite connection in autocommit mode (``isolation_level=None``); transactions are
  opened explicitly with ``BEGIN IMMEDIATE`` so the write lock is taken up front (no
  lock-upgrade deadlocks under WAL).
* ``transaction()`` is re-entrant on the same thread: the outermost call is the real
  transaction; nested calls use SAVEPOINTs, so a failing inner block can be rolled back
  alone while the outer unit of work continues (or fails as a whole).
* A re-entrant lock serialises use of the shared connection across FastAPI worker
  threads (single-process deployment, plan §14).
* Every ``sqlite3`` error is translated to a ``persistence.errors`` type.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from persistence.db import connect
from persistence.errors import (
    ConstraintViolationError,
    DatabaseUnavailableError,
    RepositoryError,
)
from persistence.migrations import apply_migrations

_BUSY_CODES = {"SQLITE_BUSY", "SQLITE_LOCKED", "SQLITE_BUSY_SNAPSHOT", "SQLITE_BUSY_TIMEOUT"}


def translate_sqlite_error(exc: sqlite3.Error) -> RepositoryError:
    code = getattr(exc, "sqlite_errorname", None)
    if isinstance(exc, sqlite3.IntegrityError):
        return ConstraintViolationError(str(exc), sqlite_code=code)
    if isinstance(exc, sqlite3.OperationalError) and (
        code in _BUSY_CODES or "locked" in str(exc).lower() or "disk i/o" in str(exc).lower()
    ):
        return DatabaseUnavailableError(str(exc))
    return RepositoryError(f"{type(exc).__name__}: {exc}")


@contextmanager
def translated_errors() -> Iterator[None]:
    try:
        yield
    except RepositoryError:
        raise
    except sqlite3.Error as exc:
        raise translate_sqlite_error(exc) from exc


class Database:
    def __init__(self, path: Path, *, busy_timeout_s: float = 10.0):
        self.path = Path(path)
        try:
            self._conn = connect(self.path)
        except sqlite3.Error as exc:
            raise translate_sqlite_error(exc) from exc
        self._conn.isolation_level = None  # explicit transactions only
        self._conn.execute(f"PRAGMA busy_timeout = {int(busy_timeout_s * 1000)}")
        self._lock = threading.RLock()
        self._depth = 0
        self._closed = False

    @classmethod
    def open(cls, path: Path, *, migrate: bool = True, busy_timeout_s: float = 10.0) -> "Database":
        db = cls(path, busy_timeout_s=busy_timeout_s)
        if migrate:
            with db._lock, translated_errors():
                apply_migrations(db._conn)
        return db

    @property
    def connection(self) -> sqlite3.Connection:
        """Raw connection for diagnostics (/ready) only; repositories use transaction()/read()."""
        return self._conn

    @property
    def in_transaction(self) -> bool:
        return self._depth > 0

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Atomic unit of work. Commits on success; rolls back everything on any exception."""
        self._ensure_open()
        with self._lock:
            depth = self._depth
            savepoint = f"sp_{depth}"
            with translated_errors():
                self._conn.execute("BEGIN IMMEDIATE" if depth == 0 else f"SAVEPOINT {savepoint}")
            self._depth = depth + 1
            try:
                with translated_errors():
                    yield self._conn
            except BaseException:
                self._depth = depth
                with translated_errors():
                    if depth == 0:
                        if self._conn.in_transaction:
                            self._conn.execute("ROLLBACK")
                    else:
                        self._conn.execute(f"ROLLBACK TO {savepoint}")
                        self._conn.execute(f"RELEASE {savepoint}")
                raise
            else:
                self._depth = depth
                try:
                    with translated_errors():
                        self._conn.execute("COMMIT" if depth == 0 else f"RELEASE {savepoint}")
                except RepositoryError:
                    if depth == 0 and self._conn.in_transaction:
                        self._conn.execute("ROLLBACK")
                    raise

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        """Serialised read access (autocommit SELECTs, or inside the caller's transaction)."""
        self._ensure_open()
        with self._lock, translated_errors():
            yield self._conn

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                if self._conn.in_transaction:
                    self._conn.execute("ROLLBACK")
                self._conn.close()
                self._closed = True

    def _ensure_open(self) -> None:
        if self._closed:
            raise RepositoryError("database handle is closed")
