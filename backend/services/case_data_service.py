"""Master data CSV import (T8; plan A8, A17, A18, §12 "Master data import").

Loads ``users.csv``, ``suppliers.csv``, ``inventory.csv`` and ``logistics_options.csv`` into SQLite.

* **All-or-nothing (A17).** Every file is parsed and validated completely first. If any error
  is found, nothing is written. Valid data is written in one transaction through
  ``ReferenceRepository.add_master_data``, so a conflict detected at write time also rolls back everything.
* **Strict validation.** Exact header sets (no missing, unknown or duplicate columns); every cell
  is read as text (pandas ``dtype=str``, no NA inference) and converted explicitly. Integers must be
  plain decimal digits, so ``1.5``, ``-1``, ``1e3``, ``+5`` and blanks are rejected rather than
  coerced. Enumerations are matched exactly (``Approved`` is not ``approved``). Values are then
  validated by the existing domain models, so the import cannot store anything the schema, the
  DB constraints or T6 would not accept.
* **Duplicates and references.** Duplicate primary keys within a file are rejected. Cross-file
  and knowledge-pack references are checked before writing: ``contract_ref`` must name a contract
  in the knowledge manifest, manifest ``supplier_scope`` IDs must be suppliers, and manifest
  approvers must be active Domain Experts.
* **Idempotent.** Re-importing identical data reports ``already_present``. A record that differs
  from the stored one is a conflict, and the whole import is rolled back: master data referenced
  by runs is never silently overwritten. Records already in the DB but absent from the files are kept.
* **Zero capacity is valid (A18).** Stock below the reorder level is valid (A11).
* Errors name the file, the CSV line, the column and the problem. Cell values are shown only
  truncated and are never interpreted; master data contains no secrets.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import ValidationError

from models.domain import InventoryItem, LogisticsOption, Supplier, User
from models.enums import Role
from persistence.errors import ConflictingWriteError, ConstraintViolationError
from persistence.repositories import Repositories
from persistence.repositories._base import WriteResult

MAX_FILE_BYTES = 1_048_576
MAX_ROWS = 10_000
_INT_RE = re.compile(r"^[0-9]{1,12}$")


@dataclass(frozen=True)
class _Spec:
    filename: str
    group: str  # add_master_data keyword
    model: type
    key: str
    columns: tuple[str, ...]
    required: tuple[str, ...]
    ints: frozenset[str] = frozenset()
    bools: frozenset[str] = frozenset()


SPECS: tuple[_Spec, ...] = (
    _Spec("users.csv", "users", User, "user_id", ("user_id", "display_name", "role", "active"),
          ("user_id", "display_name", "role", "active"), bools=frozenset({"active"})),
    _Spec("suppliers.csv", "suppliers", Supplier, "supplier_id",
          ("supplier_id", "name", "allowlist_status", "lead_time_days", "capacity_units", "unit_price_cents",
           "risk_rating", "contract_ref"),
          ("supplier_id", "name", "allowlist_status", "lead_time_days", "capacity_units", "unit_price_cents",
           "risk_rating"),
          ints=frozenset({"lead_time_days", "capacity_units", "unit_price_cents", "risk_rating"})),
    _Spec("inventory.csv", "inventory_items", InventoryItem, "item_id",
          ("item_id", "description", "stock_on_hand", "reorder_level", "demand_units"),
          ("item_id", "description", "stock_on_hand", "reorder_level", "demand_units"),
          ints=frozenset({"stock_on_hand", "reorder_level", "demand_units"})),
    _Spec("logistics_options.csv", "logistics_options", LogisticsOption, "option_id",
          ("option_id", "route", "mode", "cost_cents", "transit_days", "risk_rating"),
          ("option_id", "route", "mode", "cost_cents", "transit_days", "risk_rating"),
          ints=frozenset({"cost_cents", "transit_days", "risk_rating"})),
)


@dataclass(frozen=True)
class ImportIssue:
    file: str
    line: int | None  # CSV line number (header = line 1); None for file-level issues
    field: str | None
    message: str

    def __str__(self) -> str:
        where = self.file + (f" line {self.line}" if self.line is not None else "")
        return f"{where}" + (f" [{self.field}]" if self.field else "") + f": {self.message}"


class MasterDataImportError(RuntimeError):
    """The import was rejected; nothing was written. ``issues`` holds the row-level report."""

    def __init__(self, issues: list[ImportIssue]):
        self.issues = issues
        super().__init__(f"master data import rejected with {len(issues)} issue(s); database unchanged")


@dataclass(frozen=True)
class KnowledgeReferences:
    """References from the knowledge pack that the master data must satisfy."""

    contract_ids: frozenset[str] = frozenset()
    scoped_supplier_ids: frozenset[str] = frozenset()  # every supplier named in a supplier_scope
    approver_ids: frozenset[str] = frozenset()

    @classmethod
    def from_manifests(cls, manifest_paths: Iterable[Path]) -> "KnowledgeReferences":
        from services.knowledge_manifest import load_manifest  # local import: avoids a cycle at module load

        contracts, scoped, approvers = set(), set(), set()
        for path in manifest_paths:
            for doc in load_manifest(path).documents:
                if doc.fixture_purpose is not None:
                    continue  # test fixtures are never ingested from the real pack
                if doc.doc_type.value == "contract":
                    contracts.add(doc.doc_id)
                if doc.supplier_scope != "all":
                    scoped.update(doc.supplier_scope)
                if doc.approved_by:
                    approvers.add(doc.approved_by)
        return cls(frozenset(contracts), frozenset(scoped), frozenset(approvers))


@dataclass
class MasterData:
    users: list[User] = field(default_factory=list)
    suppliers: list[Supplier] = field(default_factory=list)
    inventory_items: list[InventoryItem] = field(default_factory=list)
    logistics_options: list[LogisticsOption] = field(default_factory=list)

    def as_kwargs(self) -> dict[str, list]:
        return {"users": self.users, "suppliers": self.suppliers, "inventory_items": self.inventory_items,
                "logistics_options": self.logistics_options}


@dataclass(frozen=True)
class ImportReport:
    counts: dict[str, dict[str, int]]  # group -> {"inserted": n, "already_present": n}
    rows_read: dict[str, int]
    dry_run: bool = False


def _show(value: str) -> str:
    text = value if len(value) <= 40 else value[:37] + "..."
    return repr(text)


def _read_frame(path: Path, spec: _Spec, issues: list[ImportIssue]) -> pd.DataFrame | None:
    name = spec.filename
    if not path.is_file():
        issues.append(ImportIssue(name, None, None, "file not found"))
        return None
    size = path.stat().st_size
    if size == 0:
        issues.append(ImportIssue(name, None, None, "file is empty"))
        return None
    if size > MAX_FILE_BYTES:
        issues.append(ImportIssue(name, None, None, f"file exceeds {MAX_FILE_BYTES} bytes"))
        return None
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        issues.append(ImportIssue(name, None, None, "file is not valid UTF-8"))
        return None
    if "\x00" in text:
        issues.append(ImportIssue(name, None, None, "file contains NUL bytes"))
        return None
    try:
        header = next(csv.reader(io.StringIO(text)), [])
    except csv.Error as exc:
        issues.append(ImportIssue(name, 1, None, f"unreadable header: {exc}"))
        return None
    header = [h.strip() for h in header]
    problems = False
    dupes = sorted({h for h in header if header.count(h) > 1})
    for col in dupes:
        issues.append(ImportIssue(name, 1, col, "duplicate column"))
        problems = True
    for col in spec.columns:
        if col not in header:
            issues.append(ImportIssue(name, 1, col, "missing column"))
            problems = True
    for col in header:
        if col not in spec.columns:
            issues.append(ImportIssue(name, 1, col or "(blank)", "unexpected column"))
            problems = True
    if problems:
        return None
    try:
        frame = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False, na_filter=False,
                            skip_blank_lines=True, on_bad_lines="error", engine="python")
    except (pd.errors.ParserError, csv.Error, ValueError) as exc:
        issues.append(ImportIssue(name, None, None, f"malformed CSV: {str(exc)[:200]}"))
        return None
    frame.columns = [c.strip() for c in frame.columns]
    if len(frame) == 0:
        issues.append(ImportIssue(name, None, None, "no data rows"))
        return None
    if len(frame) > MAX_ROWS:
        issues.append(ImportIssue(name, None, None, f"more than {MAX_ROWS} data rows"))
        return None
    return frame


def _convert_row(raw: dict[str, Any], spec: _Spec, line: int, issues: list[ImportIssue]) -> tuple[dict, set[str]]:
    """Explicit text -> type conversion. Returns converted values and the columns that already failed."""
    values: dict[str, Any] = {}
    failed: set[str] = set()
    for col in spec.columns:
        cell = raw.get(col)
        text = "" if cell is None or (isinstance(cell, float) and pd.isna(cell)) else str(cell).strip()
        if text == "":
            if col in spec.required:
                issues.append(ImportIssue(spec.filename, line, col, "required value is blank"))
                failed.add(col)
            else:
                values[col] = None
            continue
        if col in spec.ints:
            if not _INT_RE.fullmatch(text):
                issues.append(ImportIssue(spec.filename, line, col,
                                          f"must be a non-negative whole number, got {_show(text)}"))
                failed.add(col)
                continue
            values[col] = int(text)
        elif col in spec.bools:
            if text not in ("0", "1"):
                issues.append(ImportIssue(spec.filename, line, col, f"must be 0 or 1, got {_show(text)}"))
                failed.add(col)
                continue
            values[col] = text == "1"
        else:
            values[col] = text
    return values, failed


def _model_issues(exc: ValidationError, spec: _Spec, line: int, skip: set[str]) -> list[ImportIssue]:
    out = []
    for err in exc.errors(include_url=False, include_input=False):
        loc = ".".join(str(p) for p in err.get("loc", ())) or None
        if loc in skip:  # already reported by the conversion step
            continue
        out.append(ImportIssue(spec.filename, line, loc, err.get("msg", "invalid value")))
    return out


def parse_master_data(data_dir: Path, references: KnowledgeReferences | None = None) -> tuple[MasterData, dict[str, int]]:
    """Parse and validate every file. Raises ``MasterDataImportError`` listing all issues found.

    ``references`` enables the knowledge-pack reference checks; the CLI always supplies them (from the
    approved pack manifest). ``None`` skips only those checks, never the per-file validation.
    """
    issues: list[ImportIssue] = []
    data = MasterData()
    rows_read: dict[str, int] = {}
    key_lines: dict[str, dict[str, int]] = {}
    for spec in SPECS:
        frame = _read_frame(Path(data_dir) / spec.filename, spec, issues)
        if frame is None:
            continue
        rows_read[spec.group] = len(frame)
        seen: dict[str, int] = {}
        records = getattr(data, spec.group)
        for i, raw in enumerate(frame.to_dict(orient="records")):
            line = i + 2  # header is line 1; blank lines are skipped by the reader
            values, failed = _convert_row(raw, spec, line, issues)
            key = str(raw.get(spec.key, "") or "").strip()
            duplicate = False
            if key:
                if key in seen:
                    issues.append(ImportIssue(spec.filename, line, spec.key,
                                              f"duplicate {spec.key} {_show(key)} (first seen on line {seen[key]})"))
                    duplicate = True
                else:
                    seen[key] = line
            try:  # validate every remaining field too, so one report lists all problems in the row
                record = spec.model(**values)
            except ValidationError as exc:
                issues.extend(_model_issues(exc, spec, line, failed))
                continue
            if not failed and not duplicate:
                records.append(record)
        key_lines[spec.group] = seen
    if references is not None:
        issues.extend(_reference_issues(data, references, key_lines, rows_read))
    if issues:
        raise MasterDataImportError(issues)
    return data, rows_read


def _reference_issues(data: MasterData, refs: KnowledgeReferences, key_lines: dict[str, dict[str, int]],
                      rows_read: dict[str, int]) -> list[ImportIssue]:
    issues: list[ImportIssue] = []
    supplier_ids = set(key_lines.get("suppliers", {}))  # present in the file, even if the row itself is invalid
    users = {u.user_id: u for u in data.users}
    user_rows = set(key_lines.get("users", {}))
    for s in data.suppliers:
        if s.contract_ref is not None and s.contract_ref not in refs.contract_ids:
            issues.append(ImportIssue("suppliers.csv", key_lines["suppliers"].get(s.supplier_id), "contract_ref",
                                      f"{_show(s.contract_ref)} is not a contract in the knowledge pack"))
    # Only meaningful once the files parsed: a missing file was already reported.
    if "suppliers" in rows_read:
        for sid in sorted(refs.scoped_supplier_ids - supplier_ids):
            issues.append(ImportIssue("suppliers.csv", None, "supplier_id",
                                      f"supplier {_show(sid)} is named in a knowledge-pack supplier_scope but missing"))
    if "users" in rows_read:
        for uid in sorted(refs.approver_ids):
            user = users.get(uid)
            if user is None and uid in user_rows:
                continue  # the row exists but is invalid; already reported
            if user is None:
                issues.append(ImportIssue("users.csv", None, "user_id",
                                          f"knowledge-pack approver {_show(uid)} is missing"))
            elif user.role != Role.DOMAIN_EXPERT or not user.active:
                issues.append(ImportIssue("users.csv", key_lines["users"].get(uid), "role",
                                          f"knowledge-pack approver {_show(uid)} must be an active domain_expert"))
    return issues


def import_master_data(repos: Repositories, data_dir: Path, references: KnowledgeReferences | None = None, *,
                       dry_run: bool = False) -> ImportReport:
    """Validate then load all master data atomically. Raises ``MasterDataImportError``; DB unchanged on failure."""
    data, rows_read = parse_master_data(data_dir, references)
    if dry_run:
        return ImportReport({}, rows_read, dry_run=True)
    try:
        summary = repos.reference.add_master_data(**data.as_kwargs())
    except ConflictingWriteError as exc:
        raise MasterDataImportError([ImportIssue("(database)", None, None,
                                                 f"conflicts with stored master data: {exc}")]) from None
    except ConstraintViolationError as exc:
        raise MasterDataImportError([ImportIssue("(database)", None, None,
                                                 f"rejected by database constraints: {exc}")]) from None
    counts = {group: {"inserted": c.get(WriteResult.INSERTED, 0), "already_present": c.get(WriteResult.ALREADY_PRESENT, 0)}
              for group, c in summary.items()}
    return ImportReport(counts, rows_read)
