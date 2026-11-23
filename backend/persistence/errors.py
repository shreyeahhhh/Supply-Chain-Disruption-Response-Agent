"""Repository-level exceptions. Callers never see raw ``sqlite3`` errors.

Mapping (verified against SQLite 3.49.1 / Python 3.12):
* ``IntegrityError`` (CHECK, NOT NULL, FK, PK/UNIQUE, trigger RAISE(ABORT))
  -> ``ConstraintViolationError`` (or ``ConflictingWriteError`` when an existing row
  with the same stable key holds different content).
* ``OperationalError`` with SQLITE_BUSY / SQLITE_LOCKED ("database is locked")
  -> ``DatabaseUnavailableError`` (``retryable = True``).
* any other ``sqlite3.Error`` -> ``RepositoryError``.

Business code must branch on the exception *type*, never on message text, because
when several triggers reject one statement SQLite does not define which message wins.
"""

from __future__ import annotations


class RepositoryError(RuntimeError):
    """Base class for all data-access failures."""

    retryable = False


class RecordNotFoundError(RepositoryError):
    def __init__(self, entity: str, key: object):
        super().__init__(f"{entity} not found: {key!r}")
        self.entity = entity
        self.key = key


class ConstraintViolationError(RepositoryError):
    """The database rejected the operation (invalid data or invalid state transition)."""

    def __init__(self, message: str, *, sqlite_code: str | None = None):
        super().__init__(message)
        self.sqlite_code = sqlite_code


class ConflictingWriteError(ConstraintViolationError):
    """A record with the same stable key already exists with different content."""


class StateConflictError(RepositoryError):
    """The record is not in the state the caller expected (optimistic check failed)."""


class DatabaseUnavailableError(RepositoryError):
    """Locked/busy or I/O failure; the operation may succeed if retried later."""

    retryable = True
