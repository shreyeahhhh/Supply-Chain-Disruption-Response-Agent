"""Forward-only SQL migrations for app.db.

* Migration files live in ``db/migrations`` and are named ``NNNN_description.sql``.
* Each file is applied once, inside a single transaction, and recorded in
  ``schema_migrations`` with its SHA-256. ``PRAGMA user_version`` mirrors the latest version.
* Re-running is a no-op. If an applied file's content changes, startup fails with
  ``MigrationChecksumError``: applied migrations are immutable; add a new file instead.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "db" / "migrations"
_NAME_RE = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")


class MigrationError(RuntimeError):
    pass


class MigrationChecksumError(MigrationError):
    pass


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    path: Path
    sha256: str
    sql: str


def discover(directory: Path = MIGRATIONS_DIR) -> list[Migration]:
    migrations: list[Migration] = []
    for path in sorted(directory.glob("*.sql")):
        match = _NAME_RE.match(path.name)
        if not match:
            raise MigrationError(f"invalid migration file name: {path.name}")
        raw = path.read_bytes()
        migrations.append(
            Migration(int(match.group(1)), match.group(2), path, hashlib.sha256(raw).hexdigest(), raw.decode("utf-8"))
        )
    versions = [m.version for m in migrations]
    if versions != list(range(1, len(versions) + 1)):
        raise MigrationError(f"migration versions must be contiguous from 0001, found {versions}")
    return migrations


def _ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS schema_migrations (
             version    INTEGER PRIMARY KEY,
             name       TEXT NOT NULL,
             sha256     TEXT NOT NULL,
             applied_at TEXT NOT NULL
           ) STRICT"""
    )
    conn.commit()


def applied(conn: sqlite3.Connection) -> dict[int, tuple[str, str]]:
    _ensure_table(conn)
    return {row[0]: (row[1], row[2]) for row in conn.execute("SELECT version, name, sha256 FROM schema_migrations")}


def apply_migrations(conn: sqlite3.Connection, directory: Path = MIGRATIONS_DIR) -> list[int]:
    """Apply pending migrations; return the versions applied by this call."""
    conn.execute("PRAGMA foreign_keys = ON")
    done = applied(conn)
    newly_applied: list[int] = []
    for migration in discover(directory):
        if migration.version in done:
            name, digest = done[migration.version]
            if digest != migration.sha256:
                raise MigrationChecksumError(
                    f"migration {migration.version:04d}_{name} was modified after being applied"
                )
            continue
        applied_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        script = (
            "BEGIN;\n"
            + migration.sql
            + "\nINSERT INTO schema_migrations (version, name, sha256, applied_at) VALUES "
            + f"({migration.version}, '{migration.name}', '{migration.sha256}', '{applied_at}');\n"
            + f"PRAGMA user_version = {migration.version};\n"
            + "COMMIT;"
        )
        try:
            conn.executescript(script)
        except sqlite3.Error as exc:
            if conn.in_transaction:
                conn.rollback()
            raise MigrationError(f"migration {migration.version:04d}_{migration.name} failed: {exc}") from exc
        newly_applied.append(migration.version)
    return newly_applied


def current_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]
