"""T8 master data CSV import: validation, all-or-nothing writes, references, boundaries, CLI.

Tests assert that invalid input is *rejected* and that the report locates it (file, line, field),
not exact message wording.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import cli
from models.enums import AllowlistStatus
from persistence.database import Database
from persistence.repositories import Repositories
from services.case_context import CaseContext
from services.case_data_service import (
    KnowledgeReferences,
    MasterDataImportError,
    import_master_data,
    parse_master_data,
)
from services.validation_service import validate_scenario
from tests.support.knowledge import BACKEND, PACK, load_master
from tests.validation.conftest import EXPECTED, case_entry, cited, context, manifest_evidence

DATA = BACKEND / "data"
FILES = ("users.csv", "suppliers.csv", "inventory.csv", "logistics_options.csv")
TABLES = ("users", "suppliers", "inventory_items", "logistics_options")
REFS = KnowledgeReferences.from_manifests([PACK / "manifest.json"])
SECRET = "gsk_" + "S" * 40


# ---------------------------------------------------------------- helpers
@pytest.fixture()
def data_dir(tmp_path) -> Path:
    d = tmp_path / "data"
    d.mkdir()
    for name in FILES:
        shutil.copyfile(DATA / name, d / name)
    return d


@pytest.fixture()
def repos(tmp_path):
    db = Database.open(tmp_path / "app.db")
    yield Repositories.create(db)
    db.close()


def edit(data_dir: Path, name: str, transform) -> None:
    path = data_dir / name
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join(transform(lines)) + "\n", encoding="utf-8")


def replace_cell(data_dir: Path, name: str, key: str, column: str, value: str) -> None:
    def t(lines):
        header = lines[0].split(",")
        col = header.index(column)
        out = [lines[0]]
        for line in lines[1:]:
            cells = line.split(",")
            if cells[0] == key:
                cells[col] = value
            out.append(",".join(cells))
        return out
    edit(data_dir, name, t)


def rejected(data_dir: Path, refs=REFS) -> list:
    with pytest.raises(MasterDataImportError) as exc:
        parse_master_data(data_dir, refs)
    return exc.value.issues


def has_issue(issues, file, *, line=..., field=...) -> bool:
    return any(i.file == file and (line is ... or i.line == line) and (field is ... or i.field == field)
               for i in issues)


def row_counts(repos) -> dict[str, int]:
    return {table: len(records) for table, records in stored(repos).items()}


def stored(repos) -> dict:
    r = repos.reference
    return {"users": r.list_users(), "suppliers": r.list_suppliers(), "inventory_items": r.list_inventory_items(),
            "logistics_options": r.list_logistics_options()}


# ---------------------------------------------------------------- valid files
def test_shipped_master_data_imports_exactly_the_synthetic_records(repos):
    report = import_master_data(repos, DATA, REFS)
    assert report.counts == {"users": {"inserted": 6, "already_present": 0},
                             "suppliers": {"inserted": 5, "already_present": 0},
                             "inventory_items": {"inserted": 1, "already_present": 0},
                             "logistics_options": {"inserted": 3, "already_present": 0}}
    master = load_master()
    assert stored(repos) == {k: sorted(v, key=lambda m: next(iter(m.model_dump().values()))) for k, v in master.items()}


def test_reimport_is_idempotent(repos):
    import_master_data(repos, DATA, REFS)
    before = stored(repos)
    report = import_master_data(repos, DATA, REFS)
    assert all(c["inserted"] == 0 for c in report.counts.values())
    assert report.counts["suppliers"]["already_present"] == 5
    assert stored(repos) == before


def test_dry_run_validates_without_writing(repos):
    report = import_master_data(repos, DATA, REFS, dry_run=True)
    assert report.dry_run and report.rows_read["suppliers"] == 5
    assert row_counts(repos) == dict.fromkeys(TABLES, 0)


def test_utf8_bom_crlf_quoted_fields_and_blank_lines_are_accepted(data_dir):
    path = data_dir / "logistics_options.csv"
    text = path.read_text(encoding="utf-8").replace("Sea freight to Demo Plant (synthetic)",
                                                    '"Sea freight, via port (synthetic)"')
    path.write_bytes(b"\xef\xbb\xbf" + (text.replace("\n", "\r\n") + "\r\n").encode("utf-8"))
    data, _ = parse_master_data(data_dir, REFS)
    assert {o.option_id: o.route for o in data.logistics_options}["LOG-SEA-01"] == "Sea freight, via port (synthetic)"


def test_column_order_does_not_matter(data_dir):
    def t(lines):
        rows = [line.split(",") for line in lines]
        return [",".join(reversed(r)) for r in rows]
    edit(data_dir, "inventory.csv", t)
    data, _ = parse_master_data(data_dir, REFS)
    assert data.inventory_items == load_master()["inventory_items"]


# ---------------------------------------------------------------- boundaries (valid states)
def test_zero_capacity_and_zero_price_are_valid(data_dir):
    replace_cell(data_dir, "suppliers.csv", "SUP-CALDERA", "capacity_units", "0")  # plan A18
    replace_cell(data_dir, "suppliers.csv", "SUP-CALDERA", "unit_price_cents", "0")
    data, _ = parse_master_data(data_dir, REFS)
    caldera = next(s for s in data.suppliers if s.supplier_id == "SUP-CALDERA")
    assert (caldera.capacity_units, caldera.unit_price_cents) == (0, 0)


def test_stock_below_reorder_level_is_valid(data_dir):
    replace_cell(data_dir, "inventory.csv", "ITEM-VALVE-200", "stock_on_hand", "10")  # plan A11
    data, _ = parse_master_data(data_dir, REFS)
    assert data.inventory_items[0].available_on_hand == 0


@pytest.mark.parametrize("value, ok", [("1", True), ("5", True), ("0", False), ("6", False)])
def test_risk_rating_bounds(data_dir, value, ok):
    replace_cell(data_dir, "logistics_options.csv", "LOG-AIR-01", "risk_rating", value)
    if ok:
        parse_master_data(data_dir, REFS)
    else:
        assert has_issue(rejected(data_dir), "logistics_options.csv", line=2, field="risk_rating")


@pytest.mark.parametrize("value, ok", [("999999999999", True), ("1000000000000", False)])
def test_integer_length_bound(data_dir, value, ok):
    replace_cell(data_dir, "suppliers.csv", "SUP-AURORA", "capacity_units", value)
    if ok:
        parse_master_data(data_dir, REFS)
    else:
        assert has_issue(rejected(data_dir), "suppliers.csv", line=2, field="capacity_units")


def test_optional_contract_ref_may_be_blank(data_dir):
    replace_cell(data_dir, "suppliers.csv", "SUP-AURORA", "contract_ref", "")
    data, _ = parse_master_data(data_dir, REFS)
    assert next(s for s in data.suppliers if s.supplier_id == "SUP-AURORA").contract_ref is None


# ---------------------------------------------------------------- malformed values
def test_blank_unit_price_is_rejected_and_nothing_is_written(data_dir, repos):  # plan E8
    replace_cell(data_dir, "suppliers.csv", "SUP-CALDERA", "unit_price_cents", "")
    with pytest.raises(MasterDataImportError) as exc:
        import_master_data(repos, data_dir, REFS)
    assert has_issue(exc.value.issues, "suppliers.csv", line=4, field="unit_price_cents")
    assert row_counts(repos) == dict.fromkeys(TABLES, 0)


@pytest.mark.parametrize("value", ["-1", "1.5", "1e3", "+5", "12a", "1,000", " ", "NaN", "null"])
def test_non_integer_numeric_values_are_rejected(data_dir, value):
    replace_cell(data_dir, "suppliers.csv", "SUP-BRIGHTON", "lead_time_days", f'"{value}"' if "," in value else value)
    assert has_issue(rejected(data_dir), "suppliers.csv", line=3, field="lead_time_days")


@pytest.mark.parametrize("file, key, column, value", [
    ("suppliers.csv", "SUP-AURORA", "allowlist_status", "Approved"),
    ("suppliers.csv", "SUP-AURORA", "allowlist_status", "yes"),
    ("logistics_options.csv", "LOG-AIR-01", "mode", "plane"),
    ("users.csv", "U-MGR-01", "role", "manager"),
    ("users.csv", "U-MGR-01", "active", "true"),
    ("users.csv", "U-MGR-01", "active", "2"),
    ("suppliers.csv", "SUP-AURORA", "supplier_id", "SUP AURORA"),
    ("inventory.csv", "ITEM-VALVE-200", "description", ""),
])
def test_invalid_enumerations_identifiers_and_text_are_rejected(data_dir, file, key, column, value):
    replace_cell(data_dir, file, key, column, value)
    assert has_issue(rejected(data_dir), file, field=column)


def test_all_issues_are_reported_not_only_the_first(data_dir):
    replace_cell(data_dir, "suppliers.csv", "SUP-AURORA", "risk_rating", "9")
    replace_cell(data_dir, "suppliers.csv", "SUP-CALDERA", "unit_price_cents", "")
    replace_cell(data_dir, "logistics_options.csv", "LOG-SEA-01", "mode", "boat")
    issues = rejected(data_dir)
    assert has_issue(issues, "suppliers.csv", line=2, field="risk_rating")
    assert has_issue(issues, "suppliers.csv", line=4, field="unit_price_cents")
    assert has_issue(issues, "logistics_options.csv", line=3, field="mode")


# ---------------------------------------------------------------- malformed files and headers
def test_missing_column_is_rejected(data_dir):
    def t(lines):
        return [",".join(c for i, c in enumerate(line.split(",")) if i != 5) for line in lines]  # drop unit_price_cents
    edit(data_dir, "suppliers.csv", t)
    assert has_issue(rejected(data_dir), "suppliers.csv", line=1, field="unit_price_cents")


def test_unexpected_column_is_rejected(data_dir):
    edit(data_dir, "inventory.csv", lambda lines: [lines[0] + ",unit_cost"] + [line + ",5" for line in lines[1:]])
    assert has_issue(rejected(data_dir), "inventory.csv", line=1, field="unit_cost")


def test_duplicate_column_is_rejected(data_dir):
    edit(data_dir, "inventory.csv", lambda lines: [lines[0] + ",demand_units"] + [line + ",5" for line in lines[1:]])
    assert has_issue(rejected(data_dir), "inventory.csv", line=1, field="demand_units")


def test_row_with_extra_fields_is_rejected(data_dir):
    edit(data_dir, "logistics_options.csv", lambda lines: lines[:2] + [lines[2] + ",extra"] + lines[3:])
    assert has_issue(rejected(data_dir), "logistics_options.csv")


def test_row_with_missing_fields_is_rejected(data_dir):
    edit(data_dir, "logistics_options.csv", lambda lines: lines[:2] + [",".join(lines[2].split(",")[:3])] + lines[3:])
    assert has_issue(rejected(data_dir), "logistics_options.csv", line=3)


@pytest.mark.parametrize("content", [b"", b"option_id,route,mode,cost_cents,transit_days,risk_rating\n",
                                     b"\xff\xfe\x00b\x00a\x00d", b"option_id\x00,route\n"])
def test_empty_header_only_and_non_utf8_files_are_rejected(data_dir, content):
    (data_dir / "logistics_options.csv").write_bytes(content)
    issues = rejected(data_dir)
    assert has_issue(issues, "logistics_options.csv", line=None)


def test_missing_file_is_rejected(data_dir):
    (data_dir / "users.csv").unlink()
    assert has_issue(rejected(data_dir), "users.csv", line=None)


def test_oversized_file_is_rejected(data_dir):
    path = data_dir / "inventory.csv"
    path.write_text(path.read_text(encoding="utf-8") + "#" * 1_100_000, encoding="utf-8")
    assert has_issue(rejected(data_dir), "inventory.csv", line=None)


# ---------------------------------------------------------------- duplicates and references
def test_duplicate_primary_key_is_rejected_with_both_lines(data_dir):
    edit(data_dir, "suppliers.csv", lambda lines: lines + [lines[2].replace("Brighton Flow Systems", "Brighton Copy")])
    issues = rejected(data_dir)
    dup = [i for i in issues if i.file == "suppliers.csv" and i.field == "supplier_id"]
    assert dup and dup[0].line == 7 and "3" in dup[0].message


def test_exact_duplicate_row_is_also_rejected(data_dir):
    edit(data_dir, "users.csv", lambda lines: lines + [lines[1]])
    assert has_issue(rejected(data_dir), "users.csv", field="user_id")


def test_unknown_contract_reference_is_rejected(data_dir):
    replace_cell(data_dir, "suppliers.csv", "SUP-BRIGHTON", "contract_ref", "CTR-UNKNOWN-1")
    assert has_issue(rejected(data_dir), "suppliers.csv", line=3, field="contract_ref")


def test_contract_reference_must_name_a_contract_not_another_document(data_dir):
    replace_cell(data_dir, "suppliers.csv", "SUP-BRIGHTON", "contract_ref", "POL-SUPPLIER-003")
    assert has_issue(rejected(data_dir), "suppliers.csv", line=3, field="contract_ref")


def test_supplier_named_by_the_knowledge_pack_cannot_be_omitted(data_dir):
    edit(data_dir, "suppliers.csv", lambda lines: [line for line in lines if not line.startswith("SUP-CALDERA")])
    assert has_issue(rejected(data_dir), "suppliers.csv", field="supplier_id")


@pytest.mark.parametrize("change", [("role", "business_user"), ("active", "0")])
def test_knowledge_pack_approver_must_be_an_active_domain_expert(data_dir, change):
    replace_cell(data_dir, "users.csv", "U-EXP-01", *change)
    assert has_issue(rejected(data_dir), "users.csv", field="role")


def test_knowledge_pack_approver_cannot_be_missing(data_dir):
    edit(data_dir, "users.csv", lambda lines: [line for line in lines if not line.startswith("U-EXP-01")])
    assert has_issue(rejected(data_dir), "users.csv", field="user_id")


def test_official_cases_reference_imported_records():
    data, _ = parse_master_data(DATA, REFS)
    suppliers = {s.supplier_id for s in data.suppliers}
    items = {i.item_id for i in data.inventory_items}
    for case_id in EXPECTED["dataset_scope"]["official_mvp_cases"]:
        raw = json.loads((DATA / "cases" / case_entry(case_id)["signal_file"]).read_text(encoding="utf-8"))
        assert raw["affected_supplier_id"] in suppliers and raw["affected_item_id"] in items


# ---------------------------------------------------------------- atomicity and conflicts
def test_error_in_last_file_leaves_database_untouched(data_dir, repos):
    replace_cell(data_dir, "logistics_options.csv", "LOG-ROAD-01", "cost_cents", "abc")
    with pytest.raises(MasterDataImportError):
        import_master_data(repos, data_dir, REFS)
    assert row_counts(repos) == dict.fromkeys(TABLES, 0)


def test_changed_record_conflicts_and_rolls_back_the_whole_import(data_dir, repos):
    import_master_data(repos, DATA, REFS)
    before = stored(repos)
    replace_cell(data_dir, "suppliers.csv", "SUP-BRIGHTON", "capacity_units", "9999")
    edit(data_dir, "logistics_options.csv", lambda lines: lines + ["LOG-RAIL-01,Rail freight (synthetic),rail,90000,8,2"])
    with pytest.raises(MasterDataImportError) as exc:
        import_master_data(repos, data_dir, REFS)
    assert any(i.file == "(database)" for i in exc.value.issues)
    assert stored(repos) == before  # the new rail option was not written either


def test_new_records_are_added_and_existing_ones_kept(data_dir, repos):
    import_master_data(repos, DATA, REFS)
    edit(data_dir, "logistics_options.csv", lambda lines: lines + ["LOG-RAIL-01,Rail freight (synthetic),rail,90000,8,2"])
    report = import_master_data(repos, data_dir, REFS)
    assert report.counts["logistics_options"] == {"inserted": 1, "already_present": 3}


# ---------------------------------------------------------------- T6 constraints cannot be bypassed
def _ctx_from_db(repos, case_id):
    base = context(case_id)
    r = repos.reference
    return CaseContext(disruption=base.disruption, item=r.get_inventory_item(base.disruption.affected_item_id),
                       suppliers={s.supplier_id: s for s in r.list_suppliers()},
                       logistics_options={o.option_id: o for o in r.list_logistics_options()})


@pytest.mark.parametrize("case_id", EXPECTED["dataset_scope"]["official_mvp_cases"])
def test_official_golden_outcomes_are_identical_with_imported_data(repos, case_id):
    import_master_data(repos, DATA, REFS)
    ctx_db, ctx_ref = _ctx_from_db(repos, case_id), context(case_id)
    evidence = manifest_evidence(ctx_ref.disruption.signal_date)
    feasible = []
    for name, entry in case_entry(case_id)["golden_scenarios"].items():
        a = validate_scenario(name, cited(entry["proposal"], ctx_db), ctx_db, evidence)
        b = validate_scenario(name, cited(entry["proposal"], ctx_ref), ctx_ref, evidence)
        assert (a.feasible, a.figures, [(c.check, c.passed, c.violations) for c in a.checks]) == \
               (b.feasible, b.figures, [(c.check, c.passed, c.violations) for c in b.checks])
        assert a.feasible == entry["expected"]["feasible"]
        if a.feasible:
            feasible.append(name)
    assert feasible == case_entry(case_id)["expected_feasible_golden"]


def test_imported_status_and_capacity_still_drive_t6_rejections(data_dir, repos):
    import_master_data(repos, data_dir, REFS)
    stored_suppliers = {s.supplier_id: s for s in repos.reference.list_suppliers()}
    assert stored_suppliers["SUP-DUNMORE"].allowlist_status == AllowlistStatus.NOT_APPROVED
    assert stored_suppliers["SUP-EASTLAKE"].allowlist_status == AllowlistStatus.SUSPENDED
    ctx = _ctx_from_db(repos, "DEMO-005")
    evidence = manifest_evidence(ctx.disruption.signal_date)
    for name, entry in case_entry("DEMO-005")["golden_scenarios"].items():
        if any(a["supplier_id"] in {"SUP-DUNMORE", "SUP-EASTLAKE"} for a in entry["proposal"]["actions"]):
            v = validate_scenario(name, cited(entry["proposal"], ctx), ctx, evidence)
            assert not v.feasible and not next(c for c in v.checks if c.check.value == "supplier_allowlist").passed


# ---------------------------------------------------------------- error report hygiene and CLI
def test_issue_text_locates_the_problem_and_truncates_values(data_dir):
    replace_cell(data_dir, "suppliers.csv", "SUP-AURORA", "lead_time_days", "x" * 200)
    issue = next(i for i in rejected(data_dir) if i.field == "lead_time_days")
    text = str(issue)
    assert "suppliers.csv" in text and "line 2" in text and "lead_time_days" in text
    assert "x" * 60 not in text


def test_cli_seed_db_reports_rows_and_leaves_db_unchanged(data_dir, make_settings, monkeypatch, capsys):
    settings = make_settings(GROQ_API_KEY=SECRET)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    replace_cell(data_dir, "suppliers.csv", "SUP-CALDERA", "unit_price_cents", "")
    assert cli.main(["seed-db", "--data-dir", str(data_dir)]) == 1
    err = capsys.readouterr().err
    assert "suppliers.csv line 4 [unit_price_cents]" in err and SECRET not in err
    db = Database.open(settings.app_db_path)
    try:
        assert Repositories.create(db).reference.list_suppliers() == []
    finally:
        db.close()


def test_cli_seed_db_success_dry_run_and_idempotent_rerun(make_settings, monkeypatch, capsys):
    settings = make_settings(GROQ_API_KEY=SECRET)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    assert cli.main(["seed-db", "--dry-run"]) == 0
    assert cli.main(["seed-db"]) == 0
    assert cli.main(["seed-db"]) == 0
    out = capsys.readouterr().out
    assert "dry run" in out and "inserted 5, already present 0" in out and "inserted 0, already present 5" in out
    assert SECRET not in out


def test_every_problem_in_one_row_is_reported(data_dir):
    replace_cell(data_dir, "logistics_options.csv", "LOG-AIR-01", "mode", "plane")
    replace_cell(data_dir, "logistics_options.csv", "LOG-AIR-01", "transit_days", "2.5")
    issues = rejected(data_dir)
    assert has_issue(issues, "logistics_options.csv", line=2, field="mode")
    assert has_issue(issues, "logistics_options.csv", line=2, field="transit_days")


def test_invalid_row_is_not_also_reported_as_a_missing_reference(data_dir):
    replace_cell(data_dir, "suppliers.csv", "SUP-CALDERA", "unit_price_cents", "")
    replace_cell(data_dir, "users.csv", "U-EXP-01", "active", "yes")
    issues = rejected(data_dir)
    assert [(i.file, i.line, i.field) for i in issues] == [("users.csv", 4, "active"),
                                                           ("suppliers.csv", 4, "unit_price_cents")]
