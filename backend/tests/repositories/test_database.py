"""Transaction behaviour, error translation, persistence across connections, threading."""

from __future__ import annotations

import sqlite3
import threading

import pytest

from models.enums import NodeName
from persistence.database import Database
from persistence.errors import ConstraintViolationError, DatabaseUnavailableError, RepositoryError
from persistence.migrations import current_version
from persistence.repositories import Repositories


def users(db):
    with db.read() as conn:
        return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def add_user(conn, user_id, role="business_user"):
    conn.execute("INSERT INTO users (user_id, display_name, role) VALUES (?, ?, ?)", (user_id, user_id, role))


def test_open_applies_migrations(db):
    with db.read() as conn:
        assert current_version(conn) == 3


def test_commit_persists(db):
    with db.transaction() as conn:
        add_user(conn, "u1")
    assert users(db) == 1


def test_exception_rolls_back_everything(db):
    with pytest.raises(RuntimeError):
        with db.transaction() as conn:
            add_user(conn, "u1")
            add_user(conn, "u2")
            raise RuntimeError("boom")
    assert users(db) == 0
    assert not db.in_transaction


def test_constraint_failure_rolls_back_whole_unit(db):
    with pytest.raises(ConstraintViolationError):
        with db.transaction() as conn:
            add_user(conn, "u1")
            add_user(conn, "u2", role="not_a_role")  # CHECK fails
    assert users(db) == 0


def test_nested_failure_rolls_back_only_the_savepoint(db):
    with db.transaction() as conn:
        add_user(conn, "outer")
        with pytest.raises(ConstraintViolationError):
            with db.transaction() as inner:
                add_user(inner, "inner")
                add_user(inner, "outer")  # duplicate PK
        add_user(conn, "after")
    with db.read() as conn:
        assert {r[0] for r in conn.execute("SELECT user_id FROM users")} == {"outer", "after"}


def test_outer_failure_discards_committed_savepoints(db):
    with pytest.raises(RuntimeError):
        with db.transaction() as conn:
            with db.transaction() as inner:
                add_user(inner, "inner")
            raise RuntimeError("outer fails after inner succeeded")
    assert users(db) == 0


def test_raw_sqlite_errors_never_escape(db):
    with pytest.raises(RepositoryError):
        with db.transaction() as conn:
            conn.execute("SELECT * FROM no_such_table")


def test_locked_database_maps_to_unavailable(db_path, db):
    other = Database.open(db_path, busy_timeout_s=0.1)
    try:
        with db.transaction():
            with pytest.raises(DatabaseUnavailableError) as exc:
                with other.transaction():
                    pass
            assert exc.value.retryable is True
    finally:
        other.close()


def test_closed_handle_rejects_use(db_path):
    database = Database.open(db_path)
    database.close()
    with pytest.raises(RepositoryError):
        with database.transaction():
            pass


def test_data_persists_across_connections(db_path, master):
    first = Database.open(db_path)
    Repositories.create(first).reference.add_master_data(users=master["users"])
    first.close()
    second = Database.open(db_path)
    try:
        assert {u.user_id for u in Repositories.create(second).reference.list_users()} == {"mgr1", "biz1", "exp1"}
    finally:
        second.close()


def test_concurrent_threads_share_one_handle_safely(flow):
    run_id = flow.new_run()
    errors: list[BaseException] = []

    def worker(offset):
        try:
            for i in range(25):
                flow.repos.audit.record_node_started(flow.node_started(run_id, offset * 100 + i, NodeName.SIGNAL_INTAKE))
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert len(flow.repos.audit.list_node_events(run_id)) == 100


def test_sqlite_error_classes_assumption():
    """Guards the mapping in persistence/errors.py against library changes."""
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE t (x INTEGER PRIMARY KEY)")
    conn.execute("CREATE TRIGGER tr BEFORE INSERT ON t WHEN NEW.x = 2 BEGIN SELECT RAISE(ABORT, 'no'); END")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO t VALUES (2)")
