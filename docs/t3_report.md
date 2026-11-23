# T3 report: repository and data-access layer

Date: 2026-11-23 · Branch `brd-v1.3-backend` · Python 3.12.10 · SQLite 3.49.1

**Scope:** data access only. No document ingestion, RAG, Groq calls, LangGraph nodes, business rules or workflow endpoints were built.

---

## 1. Files

| File | Status | Purpose |
|---|---|---|
| `backend/persistence/errors.py` | new | Repository exception hierarchy; callers never see raw `sqlite3` errors |
| `backend/persistence/database.py` | new | `Database` handle: explicit transactions (`BEGIN IMMEDIATE`), nested SAVEPOINTs, thread lock, error translation, migrations on open |
| `backend/persistence/repositories/__init__.py` | new | `Repositories` bundle |
| `backend/persistence/repositories/_base.py` | new | Parameterised helpers; idempotent insert with replay comparison; `WriteResult` |
| `backend/persistence/repositories/reference.py` | new | Users, suppliers, inventory, logistics; all-or-nothing master-data load |
| `backend/persistence/repositories/knowledge.py` | new | Policy sources, sections, manifest tags, index builds, chunks, chunk tags, knowledge fingerprint |
| `backend/persistence/repositories/runs.py` | new | Runs (+ initial budget), disruptions, guarded status transitions, progress counters, runs per case |
| `backend/persistence/repositories/audit.py` | new | Node events (started/finished), run errors, consolidated `RunHistory` |
| `backend/persistence/repositories/evidence.py` | new | Retrieval rounds (evidence + assessments) |
| `backend/persistence/repositories/generation.py` | new | Budgets, attempts, single-shot outcome recording |
| `backend/persistence/repositories/scenarios.py` | new | Scenarios + actions + citations, derived validation status, comparisons |
| `backend/persistence/repositories/decisions.py` | new | Approval (decision + selection atomically), review cases, consultations, manual-review outcome (+ budget) |
| `backend/persistence/repositories/reports.py` | new | Reports |
| `backend/db/migrations/0002_review_consultations.sql` | new (additive) | `review_consultations` table + triggers (decision 4); index `disruptions(case_id)` (decision 2) |
| `backend/models/domain.py` | modified | `ReviewConsultation` model. **Bug fix:** `to_db_row` now chooses `*_json` columns from each field's declared type instead of a name list |
| `backend/main.py` | modified | Lifespan opens `Database` (applies migrations) and exposes `app.state.repos` |
| `backend/tests/persistence/test_migrations.py` | modified | Expects migrations 1–2 |
| `backend/tests/repositories/conftest.py` + 4 test modules | new | 53 repository tests |

**No schema redesign.** Migration 0002 only adds one table and one index; no existing table or trigger changed.

---

## 2. Repository interfaces

All writes run inside `db.transaction()`. Callers may wrap several calls in an outer `with db.transaction():` to make them one atomic unit; inner calls become savepoints. Idempotent writes return `WriteResult.INSERTED` or `WriteResult.ALREADY_PRESENT`.

| Repository | Methods |
|---|---|
| `ReferenceRepository` | `get_user`, `list_users`, `get_supplier`, `list_suppliers(ids?)`, `get_inventory_item`, `list_inventory_items`, `get_logistics_option`, `list_logistics_options(ids?)`, `add_master_data(users, suppliers, inventory_items, logistics_options)` (one transaction) |
| `KnowledgeRepository` | `register_document(source, sections, tags)`, `add_index_build(build, chunks)` (stored inactive), `activate_index_build(id)`, `get_policy_source`, `list_policy_sources`, `list_approved_policy_sources(latest_only=True)`, `get_active_index_build`, `get_chunks(ids)`, `get_chunk_by_vector_row(build, row)`, `get_chunk_tags(ids)`, `knowledge_fingerprint()` |
| `RunRepository` | `create_run(run)` (+ initial budget), `record_disruption`, `transition_status(run_id, to, expected_from?, current_node?)`, `update_progress(run_id, **allowlisted counters)`, `get_run`, `get_disruption`, `list_runs(status?, limit)`, `list_runs_for_case(case_id)` |
| `AuditRepository` | `record_node_started(event)`, `record_node_finished(run_id, step, node, status, …)`, `record_error`, `list_node_events`, `get_history(run_id) -> RunHistory` |
| `EvidenceRepository` | `record_retrieval(evidence, assessments)` (one round, atomic), `list_evidence(run_id, round?)`, `list_assessments`, `latest_retrieval_round` |
| `GenerationRepository` | `grant_budget`, `start_attempt`, `record_attempt_outcome(…, outcome, **metrics)`, `list_budgets`, `list_attempts` |
| `ScenarioRepository` | `add_scenarios(scenarios, cited_chunks?)`, `record_validation(scenario_id, results, evidence_checks, evidence_supported, validated_at)` (**returns the derived status**), `record_comparison`, `get_scenario`, `list_scenarios`, `feasible_scenario_ids`, `list_constraint_results`, `list_evidence_checks`, `list_cited_chunks`, `get_comparison` |
| `DecisionRepository` | `record_approval(decision)` (approve also selects, in the same transaction), `open_review_case`, `record_consultation`, `record_manual_review_outcome(decision, resolved_at, new_budget?)`, `list_decisions`, `get_decision_by_interrupt`, `next_decision_seq`, `get_open_review_case`, `list_review_cases`, `list_consultations`, `get_selection` |
| `ReportRepository` | `save_report`, `get_report` |

### Exceptions (callers branch on type, never on message text)

| Exception | When |
|---|---|
| `RecordNotFoundError(entity, key)` | Requested record does not exist |
| `ConstraintViolationError` | DB rejected the operation (CHECK, FK, PK, trigger) |
| `ConflictingWriteError` (subclass of the above) | Same stable key already stored with different content |
| `StateConflictError` | Optimistic status check failed or transition not allowed |
| `DatabaseUnavailableError` (`retryable=True`) | Locked/busy (SQLITE_BUSY) or I/O failure |
| `RepositoryError` | Anything else (base class) |

The mapping was verified on this machine: trigger `RAISE(ABORT)`, CHECK and PK failures all raise `sqlite3.IntegrityError` (`SQLITE_CONSTRAINT_TRIGGER` / `_CHECK` / `_PRIMARYKEY`); a held write lock raises `OperationalError` `SQLITE_BUSY`. A guard test keeps that assumption checked.

---

## 3. Transaction behaviour

| Aspect | Behaviour |
|---|---|
| Mode | One connection, autocommit (`isolation_level=None`), explicit transactions only |
| Start | `BEGIN IMMEDIATE`: write lock taken at the start, avoiding WAL lock-upgrade deadlocks |
| Success | `COMMIT` (outermost) / `RELEASE SAVEPOINT` (nested) |
| Any exception | `ROLLBACK` (outermost) / `ROLLBACK TO` + `RELEASE` (nested); the exception is re-raised, translated |
| Nesting | Re-entrant: inner failures can be caught and discarded without losing the outer unit; an outer failure discards committed inner savepoints |
| Statement abort | A trigger rejection aborts only the statement; the repository then reads the existing row (still inside the transaction) to classify conflict vs violation, and the exception rolls back the whole unit |
| Threads | `RLock` serialises the shared connection across FastAPI worker threads (single process, plan §14) |
| Busy wait | `PRAGMA busy_timeout` (default 10 s, configurable); after that `DatabaseUnavailableError` |
| Composite operations | `create_run` (run + budget 1); `add_master_data` (all or nothing, plan A17); `register_document` (source + sections + tags); `add_index_build` (build + chunks); `record_retrieval` (round); `add_scenarios` (scenarios + actions + citations); `record_validation` (4 results + evidence checks + status); `record_approval` (decision + selection); `record_manual_review_outcome` (decision + case resolution + optional budget) |

### Idempotency (T2 safeguard S2)
- **Mechanism:** writes use `INSERT … ON CONFLICT DO NOTHING` on the stable key. When nothing is inserted, the stored row is compared with the new one, **ignoring wall-clock columns** (`created_at`, `decided_at`, `started_at`, …). A re-executed node produces new timestamps but must still be recognised as the same write.
- **Outcomes:** identical → `ALREADY_PRESENT` (no-op); different → `ConflictingWriteError`. The database guarantees from T2 still apply underneath.
- **Decisions** are matched on `(run_id, interrupt_id)`.
- **Scenario replays** ignore the validation columns, which `record_validation` owns.
- **Node events:** `record_node_started` keeps an existing row unchanged, so a node re-executed after resume never overwrites `interrupted`.
- **Status transitions:** `transition_status` returns `False` if the run is already in the target state.

---

## 4. Test results (all actually run)

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest                 # 284 passed (231 from T1/T2 + 53 new), 11 deselected
.\.venv\Scripts\python.exe -m pytest -m integration  # 11 passed
```

| File | Tests | Covers |
|---|---|---|
| `test_database.py` | 12 | Migrations on open; commit; rollback on exception and on constraint failure; nested savepoint rollback; outer failure discards savepoints; raw errors never escape; **locked DB → `DatabaseUnavailableError`** (second handle on the same file); closed handle; **persistence across connections**; 4 threads × 25 concurrent writes on one handle; sqlite error-class guard |
| `test_reference_and_knowledge.py` | 16 | Gets/lists; missing records → `RecordNotFoundError`; idempotent reload; **all-or-nothing load** (a conflicting supplier rolls back users too); conflicting master record; latest approved versions only; draft excluded; new approved version changes the fingerprint (a draft does not); document re-registration idempotent/conflicting; active index, chunks, tags with scopes; build activation switches the fingerprint; tag rule violation rolls back the whole registration |
| `test_runs_and_audit.py` | 10 | Run + initial budget; run replay/conflict; **one case, many runs with separate histories**; disruption replay/conflict; missing records; idempotent/guarded/DB-guarded transitions; progress field allowlist; list runs; node event lifecycle incl. replay after `interrupted`; run errors once |
| `test_workflow_persistence.py` | 15 | Happy path and history; **every step replayed with new timestamps is a no-op**; conflicting replays rejected; status derived (never passed in); **request changes never selects**; failed approve is atomic (no decision, no selection); batch rollback in `add_scenarios`; attempt outcome once; regenerate grants budget atomically + replay; budget pairing validation; disallowed action rolls back decision, resolution and budget; escalation persisted with identity, reason and time; **Domain Expert consultation recorded** (manager or business user rejected as consultant/recorder); consultation is never a decision; **restart: reopen DB, state intact, replayed decision recognised** |

**Defects found and fixed during T3:**
1. `to_db_row` sent `None` for `EvidenceAssessment.detail` (a plain text column) to `detail_json`, because the JSON mapping was keyed on field *name*. It now uses each field's declared type.
2. A generation replay arriving after validation was misclassified as conflicting. Validation columns are now excluded from that comparison, since `record_validation` owns them.

---

## 5. Carried-forward decisions

| # | Decision | How T3 honours it |
|---|---|---|
| 1 | Verify the real LangGraph step metadata in T9; no unproven state counter | Unchanged: `node_events.step` is supplied by the caller. T9 must prove the source across interrupt/resume, replay and process restart before use |
| 2 | One disruption → many runs | `disruptions` keyed by `run_id`; index on `case_id`; `list_runs_for_case`; tests show separate run IDs and histories |
| 3 | Request changes cannot approve via an API | No repository method selects a scenario on its own; `record_approval` creates a selection **only** for `approve`, atomically; DB triggers reject any selection without an approve decision for a feasible scenario of the current run and attempt. The API in T10 will only resume LangGraph, never write decisions directly |
| 4 | Managers decide; Domain Expert consultation recorded | `review_consultations` (0002): consultant must be an active domain expert, recorder an active manager, case open; immutable; a consultation is not a decision and cannot move the run |
| 5 | Tests check rejection, not message text | All T3 tests assert exception **types**; the error module documents this rule |

---

## 6. Mapping to BRD v1.3

| BRD ref | Requirement | T3 contribution |
|---|---|---|
| §5, §9 | Persist retrieved evidence, node status, validation results, manager decision, model/embedding configuration, timestamps | `EvidenceRepository`, `AuditRepository`, `ScenarioRepository.record_validation`, `DecisionRepository`, `RunRepository.create_run` (model/embedding/index config) |
| §9 | Retrieval of entities | Workflow runs, suppliers, inventory, logistics, approved policy sources (latest versions), chunks/tags, audit history |
| §5.1, §13 | Feasible only if all checks pass and evidence-supported; failed scenario cannot be approved | Status derived in `record_validation`; failed approve is atomic and leaves nothing behind |
| §5.2, §13 | No selection without approval; decision, rationale, approver, timestamp recorded | `record_approval` (approve ⇒ selection in the same transaction; request changes/reject ⇒ none) |
| §6, §13 | Manual review outcome (retry/close), reason, reviewer, timestamp; Domain Expert consulted | `record_manual_review_outcome`, `record_consultation`, `get_history` |
| §5.2 | Reporting only after approval | `save_report` (DB requires selection) |
| §6 | Retrieval/model failures route to controlled paths | `record_attempt_outcome` stores `provider_error`/`rate_limited`/…; `record_error` |
| §10 | Reliability: invalid input and DB failures do not crash | Typed exceptions, full rollback, busy handling |
| §7 | No secrets persisted | Run config rejects key-like entries (model + DB, T2); repositories never accept API keys (`record_attempt_outcome` rejects unknown metric names) |

### Not implemented (later milestones)
- **T4:** knowledge pack and synthetic data.
- **T5:** PDF ingestion, chunking, embeddings, FAISS.
- **T6:** calculations and checks.
- **T7:** Groq calls and 429 handling.
- **T8:** CSV import with row-level error reports (`add_master_data` is its storage primitive).
- **T9:** graph nodes and interrupts.
- **T10:** API endpoints and identity.
- **T11:** Postman collection, performance test, legacy removal.
- **T12:** README.

### Open points
1. **Deterministic report content.** `report_json` must not contain wall-clock values, otherwise a re-executed Reporting node conflicts with the stored report (noted in `reports.py` for T9).
2. **Shared connection.** A single shared connection with a lock is appropriate for the single-process demo; it is not designed for multi-process deployment (plan §14).
