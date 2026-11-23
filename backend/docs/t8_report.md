# T8 report: master data CSV import

Status: complete, awaiting review. T9 not started.

## 1. Scope delivered

The administrator can load supplier, inventory, logistics and user master data from CSV into SQLite with `python cli.py seed-db`. The import follows the existing schema, models and repositories. It is all-or-nothing: plan A17 and case E8, where an incomplete supplier row (a blank `unit_price_cents`) rejects the whole import.

No schema, migration, repository-interface, graph, LLM or API changes were made. The existing write path `ReferenceRepository.add_master_data` (T3) is reused as is.

## 2. Changed files

New:
- `backend/services/case_data_service.py`: parsing, validation, reference checks, atomic import (`parse_master_data`, `import_master_data`, `KnowledgeReferences`, `ImportIssue`, `MasterDataImportError`, `ImportReport`).
- `backend/tests/case_data/test_csv_import.py`: 67 tests.
- `backend/docs/t8_report.md`: this report.

Modified:
- `backend/cli.py`: `seed-db [--data-dir DIR] [--dry-run]` subcommand. The docstring now says `seed-db` runs before `ingest`.

The shipped data files (`data/*.csv`, `data/cases/*`) are unchanged.

## 3. BRD and plan mapping

| BRD v1.3 / plan item | Implementation | Tests |
|---|---|---|
| §5/§8 structured CSV processing with pandas | `pd.read_csv(dtype=str, keep_default_na=False, na_filter=False, on_bad_lines="error")`; no type inference | the valid-file tests |
| §9 master data (Supplier, InventoryItem, LogisticsOption, User) | validated by the existing domain models; written by `add_master_data` | `test_shipped_master_data_imports_exactly_the_synthetic_records` |
| A8: master data loaded by the administrator CLI | `cli.py seed-db` | `test_cli_seed_db_*` |
| A17: all-or-nothing, row-level report, NOT NULL kept | validate everything first; one transaction; conflict → rollback | `test_blank_unit_price_is_rejected_and_nothing_is_written`, `test_error_in_last_file_leaves_database_untouched`, `test_changed_record_conflicts_and_rolls_back_the_whole_import` |
| A18: zero capacity is valid | accepted | `test_zero_capacity_and_zero_price_are_valid` |
| A11: stock below the reorder level is valid | accepted | `test_stock_below_reorder_level_is_valid` |
| E8: incomplete master data | `seed-db` exits 1, row-level report, DB unchanged | `test_cli_seed_db_reports_rows_and_leaves_db_unchanged` |
| T8 plan acceptance: idempotent seeding, dtype errors rejected | `already_present` counts; strict integer, bool and enum parsing | `test_reimport_is_idempotent`, the malformed-value tests |
| T6 constraints cannot be bypassed | enum statuses are matched exactly; values go through the same models and DB CHECKs that T6 reads | `test_imported_status_and_capacity_still_drive_t6_rejections`, `test_official_golden_outcomes_are_identical_with_imported_data` |

## 4. Validation rules

**File level**
- The file must exist, be non-empty, be at most 1 MiB and be UTF-8 (a BOM is accepted). NUL bytes are not allowed.
- It must contain at least one data row and at most 10,000.
- Malformed CSV, such as a row with extra fields, rejects the file.

**Header**
- Columns must be exactly the expected set: none missing, none unexpected, no duplicates. Column order is free.

**Cells**
- Every value is read as text and trimmed.
- Required columns must not be blank. Only `suppliers.contract_ref` is optional.
- Integers must be plain digits, 1–12 of them. `-1`, `1.5`, `1e3`, `+5`, `1,000`, `NaN` and `null` are rejected, not coerced.
- `active` must be `0` or `1`.
- Enumerations must match exactly: `allowlist_status` ∈ {approved, not_approved, suspended}; `mode` ∈ {air, sea, road, rail}; `role` ∈ the five roles. `Approved` is rejected.
- The domain models then enforce ID patterns, text lengths, `risk_rating` from 1 to 5 and non-negative amounts.

**Duplicates**
- A repeated primary key within a file is rejected, and the report names both lines. This includes exact duplicate rows.

**References (before anything is written)**
These are checked against the approved knowledge-pack manifest; fixture documents are ignored.
- `contract_ref` must name a *contract* document (`CTR-AURORA-2026`). A policy or SOP ID is rejected.
- Every supplier named in a manifest `supplier_scope` must be present in `suppliers.csv`.
- Every manifest approver must be present in `users.csv` as an **active** `domain_expert`. This is required for the later `ingest` step.
- The official cases DEMO-001 to DEMO-005 reference only imported supplier and item IDs (test).

**Against stored data**
- Identical records are reported as `already_present`.
- A record whose content differs from the stored one is a conflict, and the whole import is rolled back. Master data referenced by runs is never overwritten.
- Records in the DB but absent from the files are kept, because they may be referenced by runs.

**Report**
- Every problem is reported, including several in one row, as `file line N [column]: problem`.
- An invalid row is not also reported as a missing reference.
- Cell values are truncated to 40 characters. No settings or secrets are ever included; a test sets a sentinel API key and asserts it never appears.

## 5. Import examples (actual output)

```
$ python cli.py seed-db --dry-run
validation passed (dry run, nothing written): users=6, suppliers=5, inventory_items=1, logistics_options=3
exit=0

$ python cli.py seed-db
users             : inserted 6, already present 0
suppliers         : inserted 5, already present 0
inventory_items   : inserted 1, already present 0
logistics_options : inserted 3, already present 0
exit=0

$ python cli.py seed-db            # rerun
users             : inserted 0, already present 6
suppliers         : inserted 0, already present 5
inventory_items   : inserted 0, already present 1
logistics_options : inserted 0, already present 3
exit=0
```

The bad-file example used a copy of `data/` with a blank CALDERA price, an unknown contract, a duplicate BRIGHTON row (`Approved`, capacity `-1`), and air freight with mode `plane` and transit `2.5`:

```
$ python cli.py seed-db --data-dir bad/
seed-db failed: master data import rejected with 7 issue(s); database unchanged
  - suppliers.csv line 4 [unit_price_cents]: required value is blank
  - suppliers.csv line 7 [capacity_units]: must be a non-negative whole number, got '-1'
  - suppliers.csv line 7 [supplier_id]: duplicate supplier_id 'SUP-BRIGHTON' (first seen on line 3)
  - suppliers.csv line 7 [allowlist_status]: Input should be 'approved', 'not_approved' or 'suspended'
  - logistics_options.csv line 2 [transit_days]: must be a non-negative whole number, got '2.5'
  - logistics_options.csv line 2 [mode]: Input should be 'air', 'sea', 'road' or 'rail'
  - suppliers.csv line 2 [contract_ref]: 'CTR-UNKNOWN' is not a contract in the knowledge pack
exit=1
```

## 6. Tests (run from `backend/`)

| Suite | Command | Result |
|---|---|---|
| T8 | `.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q tests/case_data` | **67 passed** |
| Default (T1–T8, offline) | `.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q` | **643 passed**, 34 deselected (576 after T7, plus 67) |
| Integration | `.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q -m integration` | **28 passed** |

The live Groq suite was not rerun for T8, since no LLM code changed.

Coverage of the user's T8 list:
- **Valid files:** shipped data, BOM, CRLF, quoted commas, blank lines, column order, dry run, idempotent rerun, adding new records.
- **Malformed files:** empty file, header only, non-UTF-8, NUL bytes, oversized file, missing file, extra fields, missing fields.
- **Missing, unexpected and duplicate columns.**
- **Duplicate records:** same key with different content, and exact duplicate rows.
- **Invalid references:** unknown contract, non-contract document, a scoped supplier omitted, an approver missing, inactive or of the wrong role.
- **Boundaries:** risk 1/5 accepted and 0/6 rejected; 12-digit integers accepted and 13-digit rejected; zero capacity, zero price and stock below the reorder level accepted; a blank optional `contract_ref` accepted.
- **Atomicity:** an error in the last file leaves the DB empty; a conflicting changed record rolls back the new records in other files as well.
- **Official outcomes:** for each of DEMO-001 to DEMO-005, every golden scenario validated against DB-imported data gives identical figures, checks, violations and feasibility to the reference data, and the documented feasible set.

**Mutation check.** Loosening the integer rule failed 5 tests, and disabling the reference checks failed 6. Allowing a duplicate record into the parsed list did not fail any test. That is expected: the duplicate is still reported, so the import is still rejected.

## 7. Assumptions and deviations (for review)

1. **Data flags are deferred to T9.** The plan's T8 row says "data flags as specified", but plan §7.3 defines them inside the *Supplier Context* graph node. They need a disruption, such as a supplier deleted after the signal was accepted, or no alternative supplier for the affected item. Master data is complete by construction (A17), so the import has nothing to flag. I propose implementing them with the node in T9.
2. **The import is additive and never overwrites.** Changing an existing record (for example a supplier's capacity) through CSV is rejected as a conflict, because runs and scenarios reference master data by ID and the T3 repository is immutable by design. A deliberate master-data *update* workflow would be new functionality; it is not added.
3. **Knowledge-pack reference checks.** The CLI always applies them, using `knowledge_pack/manifest.json`. The Python API skips them only when `references=None` is passed; the per-file validation always runs.
4. **Cell values are trimmed.** Surrounding whitespace is removed before validation, and enumeration case is *not* normalised.
5. **Test location.** Tests are in `tests/case_data/`, following the existing per-area layout, instead of the plan's indicative `unit/test_case_data.py`.
6. **Limits.** The 1 MiB and 10,000-row limits are local safety limits for the MVP and are well above the synthetic data.

## 8. Commit

See `git log` for "T8: master data CSV import (seed-db)". The hash is given in the review message.
