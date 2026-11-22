from __future__ import annotations

from persistence.checkpointer import checkpointer_report, open_checkpointer
from persistence.db import connect, connectivity_report


def test_app_db_connectivity_and_pragmas(tmp_path):
    conn = connect(tmp_path / "nested" / "app.db")
    try:
        report = connectivity_report(conn)
        assert report["select_1"] is True
        assert report["journal_mode"] == "wal"
        assert report["foreign_keys"] is True
        conn.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
        conn.execute("CREATE TABLE child (id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES parent(id))")
        try:
            conn.execute("INSERT INTO child (id, parent_id) VALUES (1, 999)")
            raised = False
        except Exception:
            raised = True
        assert raised, "foreign keys must be enforced"
    finally:
        conn.close()
    assert (tmp_path / "nested" / "app.db").exists()


def test_checkpointer_setup_creates_tables(tmp_path):
    saver, conn = open_checkpointer(tmp_path / "checkpoints.db")
    try:
        assert checkpointer_report(conn)["has_checkpoints_table"] is True
        saver.setup()  # idempotent
    finally:
        conn.close()
