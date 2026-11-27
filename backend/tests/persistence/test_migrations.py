from __future__ import annotations

import shutil

import pytest

from persistence.db import connect
from persistence.migrations import (
    MIGRATIONS_DIR,
    MigrationChecksumError,
    MigrationError,
    apply_migrations,
    current_version,
    discover,
)

EXPECTED_TABLES = {
    "users", "suppliers", "inventory_items", "logistics_options", "policy_sources", "policy_sections",
    "section_tags", "index_builds", "document_chunks", "workflow_runs", "disruptions", "node_events",
    "run_errors", "retrieved_evidence", "evidence_assessments", "generation_budgets", "generation_attempts",
    "response_scenarios", "scenario_actions", "constraint_results", "evidence_checks", "scenario_evidence",
    "comparisons", "manual_review_cases", "manager_decisions", "scenario_selections", "reports",
    "schema_migrations", "review_consultations", "case_reference_claims", "recovery_analyses",
    "knowledge_approvals", "admin_events", "runtime_settings",
}


def objects(conn, kind):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = ?", (kind,))}


def test_fresh_database_gets_full_schema(tmp_path):
    conn = connect(tmp_path / "app.db")
    assert apply_migrations(conn) == [1, 2, 3, 4, 5]
    assert objects(conn, "table") == EXPECTED_TABLES
    assert "chunk_tags" in objects(conn, "view")
    assert {"one_active_index", "one_open_review_per_run"} <= objects(conn, "index")
    assert len(objects(conn, "trigger")) >= 60
    assert current_version(conn) == 5
    row = conn.execute("SELECT version, name, sha256 FROM schema_migrations WHERE version = 1").fetchone()
    assert (row[0], row[1]) == (1, "initial_schema") and row[2] == discover()[0].sha256
    conn.close()


def test_reapplying_is_a_no_op(tmp_path):
    conn = connect(tmp_path / "app.db")
    apply_migrations(conn)
    before = conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0]
    assert apply_migrations(conn) == []
    assert conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0] == before
    assert conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 5
    conn.close()


def test_persisted_across_reconnect(tmp_path):
    path = tmp_path / "app.db"
    conn = connect(path)
    apply_migrations(conn)
    conn.close()
    conn = connect(path)
    assert apply_migrations(conn) == [] and current_version(conn) == 5
    conn.close()


def test_modified_applied_migration_is_detected(tmp_path):
    mig_dir = tmp_path / "migrations"
    shutil.copytree(MIGRATIONS_DIR, mig_dir)
    conn = connect(tmp_path / "app.db")
    apply_migrations(conn, mig_dir)
    target = mig_dir / "0001_initial_schema.sql"
    target.write_text(target.read_text(encoding="utf-8") + "\n-- edited\n", encoding="utf-8")
    with pytest.raises(MigrationChecksumError):
        apply_migrations(conn, mig_dir)
    conn.close()


def test_failed_migration_rolls_back_completely(tmp_path):
    mig_dir = tmp_path / "migrations"
    shutil.copytree(MIGRATIONS_DIR, mig_dir)
    (mig_dir / "0006_broken.sql").write_text(
        "CREATE TABLE half_done (x INTEGER) STRICT;\nTHIS IS NOT SQL;\n", encoding="utf-8")
    conn = connect(tmp_path / "app.db")
    with pytest.raises(MigrationError):
        apply_migrations(conn, mig_dir)
    assert "half_done" not in objects(conn, "table")
    assert current_version(conn) == 5  # 0001-0005 committed, 0006 rolled back
    assert conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0] == 5
    conn.close()


def test_non_contiguous_or_badly_named_files_are_rejected(tmp_path):
    (tmp_path / "0002_gap.sql").write_text("SELECT 1;", encoding="utf-8")
    with pytest.raises(MigrationError, match="contiguous"):
        discover(tmp_path)
    (tmp_path / "bad-name.sql").write_text("SELECT 1;", encoding="utf-8")
    with pytest.raises(MigrationError, match="invalid migration file name"):
        discover(tmp_path)


def test_all_tables_are_strict(db):
    for table in EXPECTED_TABLES:
        sql = db.execute("SELECT sql FROM sqlite_master WHERE name = ?", (table,)).fetchone()[0]
        assert sql.rstrip().upper().endswith("STRICT"), table


def test_foreign_keys_are_consistent_after_migration(db):
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
