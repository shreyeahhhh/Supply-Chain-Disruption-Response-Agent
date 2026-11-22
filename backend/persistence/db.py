"""SQLite connection factory for business and audit data (app.db).

The schema itself is introduced in T3; T1 only provides connectivity with the
PRAGMAs required by the plan (WAL journal, foreign keys, busy timeout).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path


def connect(path: Path) -> sqlite3.Connection:
    """Open a connection with WAL, foreign keys and a busy timeout enabled."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


def connectivity_report(conn: sqlite3.Connection) -> dict:
    """Return a small, secret-free report proving the connection works."""
    select_one = conn.execute("SELECT 1").fetchone()[0]
    journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    foreign_keys = conn.execute("PRAGMA foreign_keys").fetchone()[0]
    return {
        "select_1": select_one == 1,
        "journal_mode": str(journal_mode).lower(),
        "foreign_keys": bool(foreign_keys),
        "sqlite_version": sqlite3.sqlite_version,
    }
