"""scripts/presentation_data.py: reset touches only runtime files; the loader only uses official cases."""

from __future__ import annotations

import importlib.util
import json

from tests.support.knowledge import BACKEND

spec = importlib.util.spec_from_file_location("presentation_data", BACKEND / "scripts" / "presentation_data.py")
presentation_data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(presentation_data)


def test_reset_targets_only_runtime_files(tmp_path):
    for name in ("app.db", "app.db-wal", "checkpoints.db", "checkpoints.db-shm", ".gitkeep", "notes.txt"):
        (tmp_path / name).write_text("x")
    (tmp_path / "index").mkdir()
    targets = {p.name for p in presentation_data.runtime_files(tmp_path)}
    assert targets == {"app.db", "app.db-wal", "checkpoints.db", "checkpoints.db-shm", "index"}


def test_reset_requires_confirmation(tmp_path, monkeypatch, capsys):
    (tmp_path / "app.db").write_text("x")
    monkeypatch.setattr(presentation_data, "load_settings",
                        lambda: type("S", (), {"storage_dir": tmp_path})())
    assert presentation_data.main(["reset"]) == 1 and (tmp_path / "app.db").exists()
    assert presentation_data.main(["reset", "--yes"]) == 0 and not (tmp_path / "app.db").exists()


def test_official_scope_excludes_negative_fixtures():
    expected = json.loads((BACKEND / "data" / "cases" / "expected_outcomes.json").read_text(encoding="utf-8"))
    assert expected["dataset_scope"]["official_mvp_cases"] == ["DEMO-001", "DEMO-002", "DEMO-003", "DEMO-004", "DEMO-005"]
    assert set(expected["dataset_scope"]["negative_test_fixtures"]) == {"DEMO-006", "DEMO-007"}
