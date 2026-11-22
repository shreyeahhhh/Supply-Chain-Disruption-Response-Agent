"""LangGraph SQLite checkpointer factory (checkpoints.db).

Verified API for langgraph-checkpoint-sqlite 3.1.3: ``SqliteSaver(conn)`` takes a
caller-owned ``sqlite3.Connection``. ``SqliteSaver.from_conn_string`` is a context
manager and therefore unsuitable for a long-lived application.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver


def open_checkpointer(path: Path) -> tuple[SqliteSaver, sqlite3.Connection]:
    """Open (and create if needed) the checkpoint database; caller closes the connection."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=10.0)
    saver = SqliteSaver(conn)
    saver.setup()
    return saver, conn


def checkpointer_report(conn: sqlite3.Connection) -> dict:
    tables = sorted(
        row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    )
    return {"tables": tables, "has_checkpoints_table": "checkpoints" in tables}
