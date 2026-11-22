# T2 report: domain schemas, shared state and SQLite schema

Date: 2026-11-22 · Branch `brd-v1.3-backend` · Python 3.12.10 · SQLite 3.49.1

**Scope** (per your T2 brief):
- Pydantic domain schemas and the typed LangGraph state;
- the SQLite business-data schema with constraints and state-transition triggers;
- the migration runner;
- migration, validation and persistence tests.

**Not in scope:** repositories (T3), knowledge pack (T4), retrieval (T5), calculations (T6), LLM calls (T7), graph nodes (T9) and workflow API endpoints (T10). None of these were built.

---

## 1. Files

| File | Status | Purpose |
|---|---|---|
| `backend/models/enums.py` | new | Every closed vocabulary: 10 node names (8 BRD + 2 control), workflow/node/evidence/validation/decision/review statuses, tags and their allowed doc types, status-transition table |
| `backend/models/ids.py` | new | Stable IDs: `run_id` (UUID4, generated once), `scenario_id`, `chunk_id`, `interrupt_id`, approval-pause sequence |
| `backend/models/signal.py` | new | `DisruptionSignal` upload schema (JSON, `extra=forbid`, strict ints, money as decimal string or int, date order) |
| `backend/models/domain.py` | new | 27 Pydantic models for BRD §9 entities and audit records; `derive_validation_status`; `to_db_row` / `from_db_row` |
| `backend/models/llm_schemas.py` | new | Strict-mode wire-schema builder with per-run enums; compliance checker; Python-side proposal validation |
| `backend/models/api_models.py` | new | Decision and manual-review request models (no free-text action field) |
| `backend/graph/state.py` | new | `WorkflowState` TypedDict, BRD §6 mapping, `make_initial_state`, JSON round-trip guard |
| `backend/db/migrations/0001_initial_schema.sql` | new | The BRD "database script": 27 STRICT tables, 1 view, 7 indexes, 63 triggers |
| `backend/persistence/migrations.py` | new | Forward-only, checksum-verified migration runner (`schema_migrations`, `PRAGMA user_version`) |
| `backend/main.py` | modified | Applies migrations at startup |
| `backend/routers/health_routes.py` | modified | `/ready` reports `schema_version` and requires it to be current |
| `backend/tests/unit/test_signal_schema.py`, `test_domain_models.py`, `test_llm_schemas.py`, `test_state.py` | new | Validation tests |
| `backend/tests/persistence/conftest.py` | new | Migrated temp DB + builder that drives runs through real models and triggers |
| `backend/tests/persistence/test_migrations.py`, `test_schema_enums.py`, `test_workflow_constraints.py`, `test_validation_constraints.py`, `test_idempotency.py`, `test_roundtrip.py` | new | Migration, constraint, idempotency and round-trip tests |
| `BACKEND_IMPLEMENTATION_PLAN.md` (outside the repo) | modified | Revision 3.1: safeguards S1 (§5.5a) and S2 (§6.1); T2 scope note |

---

## 2. Entity-relationship diagram

```mermaid
erDiagram
    users ||--o{ workflow_runs : submits
    users ||--o{ manager_decisions : "decides (actor_id)"
    workflow_runs ||--|| disruptions : "has signal"
    workflow_runs ||--o{ node_events : records
    workflow_runs ||--o{ run_errors : records
    workflow_runs ||--o{ retrieved_evidence : retrieves
    workflow_runs ||--o{ evidence_assessments : assesses
    workflow_runs ||--o{ generation_budgets : grants
    generation_budgets ||--o{ generation_attempts : contains
    generation_attempts ||--o{ response_scenarios : produces
    response_scenarios ||--o{ scenario_actions : "has actions"
    response_scenarios ||--|{ constraint_results : "4 checks"
    response_scenarios ||--o{ evidence_checks : "claim checks"
    response_scenarios ||--o{ scenario_evidence : cites
    workflow_runs ||--o{ comparisons : ranks
    workflow_runs ||--o{ manual_review_cases : opens
    manual_review_cases ||--o| manager_decisions : "resolved by"
    workflow_runs ||--o{ manager_decisions : records
    manager_decisions ||--o| scenario_selections : "approve yields"
    response_scenarios ||--o| scenario_selections : "selected as"
    scenario_selections ||--o| reports : "reported in"
    suppliers ||--o{ scenario_actions : supplies
    logistics_options ||--o{ scenario_actions : ships
    inventory_items ||--o{ scenario_actions : item
    suppliers ||--o{ disruptions : affected
    inventory_items ||--o{ disruptions : affected
    policy_sources ||--o{ policy_sections : contains
    policy_sections ||--o{ section_tags : "tagged by manifest"
    policy_sections ||--o{ document_chunks : chunked
    index_builds ||--o{ document_chunks : indexes
    index_builds ||--o{ workflow_runs : "used by"
    document_chunks ||--o{ retrieved_evidence : "retrieved as"
    document_chunks ||--o{ scenario_evidence : "cited as"
```

Key design points:
- **Selection is its own table.** `scenario_selections` (PK `run_id`) is separate from feasibility (`response_scenarios.validation_status`) and ranking (`comparisons`). `response_scenarios` has no `selected` column.
- **One disruption per run.** `disruptions` is keyed by `run_id`, so the same synthetic `case_id` can be re-run without collisions.
- **Decisions in one table.** `manager_decisions` holds both approval decisions (`approve` / `reject` / `request_changes`) and manual-review outcomes (`retry_retrieval` / `regenerate` / `close` / `escalate`); the `kind` column and a CHECK pair them correctly. Every row has `actor_id`, `rationale` (≥ 10 chars) and `decided_at`.
- **Explicit status columns:**

  | Status | Column |
  |---|---|
  | Workflow | `workflow_runs.status` |
  | Node | `node_events.status` |
  | Chunk evidence | `retrieved_evidence.evidence_status` |
  | Query evidence | `evidence_assessments.status` |
  | Validation | `response_scenarios.validation_status`, `constraint_results.passed`, `evidence_checks.passed` |
  | Manual review | `manual_review_cases.status` |

- **Ten node names:** `node_events.node` and `workflow_runs.current_node` accept exactly the 8 BRD nodes plus `manual_review` and `controlled_error`.

---

## 3. Migration details

- **Runner:** `persistence/migrations.py` discovers `db/migrations/NNNN_name.sql` files (versions must be contiguous from 0001). It applies each pending file in one transaction together with its `schema_migrations` row (version, name, SHA-256, applied_at) and `PRAGMA user_version`.
- **Repeat runs:** re-running is a no-op. An applied file whose content changed raises `MigrationChecksumError`. A failing migration rolls back completely.
- **Startup:** `main.py` applies migrations in the FastAPI lifespan. `/ready` reports `schema_version` and is not ready if it is behind.
- **Schema contents:** 27 STRICT tables + `schema_migrations`, view `chunk_tags`, partial unique indexes `one_active_index` and `one_open_review_per_run`, and 63 triggers.
- **Trigger groups:**
  1. **Append-only / immutable:** decisions, selections, reports, evidence, assessments, budgets, scenario actions, constraint results, evidence checks, comparisons, tags, disruptions; runs cannot be deleted.
  2. **Run status machine:**
     - allowed transitions: `in_progress → {awaiting_approval, manual_review, completed, failed}`; `awaiting_approval → {in_progress, manual_review, failed}`; `manual_review → {in_progress, closed, escalated, failed}`; terminal states are frozen;
     - preconditions: `awaiting_approval` needs a comparison and ≥ 2 feasible scenarios **of the current attempt**; `completed` needs a report; leaving approval needs the matching decision; leaving review needs the matching reviewer decision; a run with a selection can never enter review, closed or escalated;
     - counters, limits and identity cannot move backwards.
  3. **Validation:**
     - scenarios are inserted `pending`;
     - all four checks must be recorded before validation;
     - `feasible` requires 4 passed checks plus supported evidence with no failed evidence check;
     - a fully passing, supported scenario cannot be marked infeasible;
     - validated scenarios and their results are frozen;
     - comparisons may rank only feasible scenarios of the same attempt and may never contain `selected`.
  4. **Decisions:**
     - sequential `decision_seq`;
     - only an active `supply_chain_manager` may decide;
     - approval decisions only while `awaiting_approval` and for the current budget/attempt;
     - `approve` only for a feasible scenario of this run and attempt;
     - manual-review decisions only for the open case and only for an action in its `allowed_actions`.
  5. **Manual review:**
     - cases open only in `manual_review`;
     - `close` and `escalate` are always allowed;
     - **evidence reasons can never offer `regenerate`**;
     - at the retry limit only close/escalate is allowed;
     - cases move open → resolved only, referencing the outcome decision.
  6. **Evidence and knowledge:**
     - retrieved chunks must belong to an approved policy source, and citation metadata (doc, version, page, section, doc_type) must match the chunk;
     - rank 1–3 only;
     - tag/doc-type compatibility, with scope modes air-only or non-air;
     - only one active index build.
  7. **Budgets and attempts:**
     - sequential;
     - attempts are bounded by the budget size;
     - only the latest budget may receive attempts;
     - a new budget needs a manual-review retry decision;
     - an attempt's outcome is recorded once.
  8. **Idempotent replays:**
     - validating BEFORE INSERT triggers skip when the key already exists, so an **identical** replay reaches the PK/UNIQUE constraint and is a no-op under `ON CONFLICT DO NOTHING`, while a plain duplicate INSERT fails;
     - a decision, selection or report replay with **different** content is rejected.

### Idempotent-write inventory (safeguard S2)
Full table in plan §6.1.

| Record | Stable key enforced by the DB |
|---|---|
| Workflow runs | `run_id` |
| Node events | `(run_id, step, node)` |
| Retrieved evidence | `(run_id, retrieval_round, query_id, rank)` + `(…, chunk_id)` |
| Assessments | `(run_id, retrieval_round, query_id)` |
| Budgets / attempts | `(run_id, budget_seq[, attempt])` |
| Scenarios | derived `scenario_id` (a CHECK enforces the derivation) |
| Actions, checks | `(scenario_id, action_idx)`, `(scenario_id, check_name)`, `(scenario_id, claim_ref, required_tag)` |
| Comparisons | `(run_id, budget, attempt)` |
| Review cases | `(run_id, review_seq)` + one open per run |
| Decisions | `(run_id, decision_seq)` + `(run_id, interrupt_id)` |
| Selections, reports | `run_id` |

`evidence_checks.required_tag` is NOT NULL (sentinel `membership_only`), because SQLite treats NULLs inside a composite primary key as distinct, which would allow duplicate rows.

---

## 4. Test results (all actually run)

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest                 # default: unit + API + persistence
.\.venv\Scripts\python.exe -m pytest -m integration  # real MiniLM, FAISS, PyMuPDF, Groq client, restart
```

| Suite | Result |
|---|---|
| Default (`pytest`) | **231 passed**, 0 failed (10.6 s) |
| Integration (`pytest -m integration`) | **11 passed** (20.7 s), unchanged from T1 |

| File | Tests | Covers |
|---|---|---|
| `unit/test_signal_schema.py` | 25 | Valid signal; 16 invalid variants (extra field, bad dates/order, strict ints, float money, >2 decimals, negative capacity…); 6 missing fields; zero remaining capacity valid |
| `unit/test_domain_models.py` | 39 | Stable IDs; feasibility derivation for each failing check; scenario-id derivation; no `selected` field; approval/manual-review decision pairing; identity, rationale and aware timestamp; API requests reject free-text actions; tags; approved-only evidence; secrets in run config rejected |
| `unit/test_llm_schemas.py` | 20 | Wire schema strict-compliant; per-run enums; no decision fields; checker detects violations; 13 invalid proposal cases |
| `unit/test_state.py` | 8 | All keys initialised; JSON round trip; BRD §6 coverage; `node_history` is the only reducer; status table mirrors the DB |
| `persistence/test_migrations.py` | 8 | Fresh apply, no-op re-apply, reconnect, checksum tamper, rollback of a failing migration, file-name rules, STRICT tables, FK/integrity check |
| `persistence/test_schema_enums.py` | 21 | Every Python enum equals its SQL CHECK list; 8 BRD nodes + 2 control nodes |
| `persistence/test_workflow_constraints.py` | 38 | Happy path through all DB states; status machine; ≥2 feasible of the current attempt before approval; approval rules (infeasible, other run, previous attempt, non-manager, short rationale); immutability; selection rules; reporting; manual review, retry limit and escalation |
| `persistence/test_validation_constraints.py` | 26 | Each failed check blocks feasibility; unsupported evidence blocks feasibility; results frozen; approved-only evidence even when the row claims approved; citation metadata; rank ≤ 3; tag rules; one active index; zero capacity valid; incomplete supplier rejected |
| `persistence/test_idempotency.py` | 14 | Identical replays are no-ops (run, decision before and after the run moves on, review case, scenario and actions, checks, attempt, evidence, node event, selection, report); plain duplicates fail; 5 kinds of conflicting decision replay rejected; selection/report tampering rejected |
| `persistence/test_roundtrip.py` | 10 | Model → row → model equality for reference data, tags, run, disruption, scenario with actions, checks, decisions, selection, report, review case, evidence |

**Defects found and fixed during T2:**
- **Strict JSON validation:** `validate_proposals` used strict Python-mode validation, which rejected JSON arrays for tuple fields. It now validates in JSON mode, so `"600"` is still rejected as a non-integer.
- **Test expectations:** five persistence tests expected a specific trigger message where several triggers can veto the same statement (SQLite does not define their order). The tests now accept either message; the statements were always rejected.

---

## 5. Requirement-to-implementation mapping (BRD v1.3), T2 scope

| BRD ref | Requirement | T2 implementation | Status |
|---|---|---|---|
| §9 | Entities User … WorkflowRun | 27 models + tables (mapping in plan §6) | ✅ schema |
| §5, §9 | Persist evidence, node status, validation results, manager decision, model/embedding config, timestamps | `retrieved_evidence`, `node_events`, `constraint_results`/`evidence_checks`, `manager_decisions`, `workflow_runs.llm_*`/`embedding_model`/`index_build_id`/`config_json`, timestamps on every record | ✅ schema; writing them is T3/T9 |
| §5.2 | Eight nodes + routing incl. manual review and controlled error | `NodeName` (10), `node_events.node`, `workflow_runs.current_node`, status machine | ✅ representable; graph is T9 |
| §5.1, §13 | Any failed check → infeasible; feasible = all checks + evidence | `derive_validation_status`; DB triggers on `validation_status` | ✅ enforced (model + DB) |
| §5.2, §6 | ≥ 2 feasible before approval, else regenerate/manual review | Trigger on `→ awaiting_approval` (current attempt only); budget/attempt tables and limits | ✅ enforced at DB level; routing in T9 |
| §5.2, §13 | Decision approve/reject/request changes with rationale, approver, timestamp | `ApprovalDecision`, `manager_decisions` CHECKs + triggers, immutable | ✅ |
| §5.1, §13 | No selection without approval; failed scenario cannot be approved | `scenario_selections` requires an approve decision for that feasible scenario; approve trigger | ✅ |
| §6, §13 | Rejection / request changes → regeneration or manual review | Transition triggers require the matching decision; reject cannot resume generation directly | ✅ DB; routing T9 |
| §6, §13 | Manual review: retry or close, outcome/reason/reviewer/timestamp stored; nothing selected or reported during review | `manual_review_cases` + manual-review decisions; selection and report blocked for runs in review, closed or escalated | ✅ |
| §5.2 | Reporting only after approval | `reports` requires the selection; `completed` requires the report | ✅ |
| §5, §15 | Approved evidence only; top-3; source metadata | `retrieved_evidence` approval CHECK + trigger joining `policy_sources`; rank 1–3; doc/version/page/section/chunk/score columns | ✅ schema; retrieval T5 |
| §5.2 | Missing/stale evidence states | `ChunkEvidenceStatus`, `EvidenceAssessmentStatus` incl. `index_outdated` distinct from `stale_source` | ✅ representable; logic T5 |
| §5.2 | Signal validated (type, size, schema) | `DisruptionSignal` schema | ✅ schema; type/size checks in T9/T10 |
| §6 | Shared state contents | `WorkflowState` + `BRD_STATE_REQUIREMENTS` test | ✅ |
| §7 | Model output schema-validated before storage/display | `build_wire_schema` (strict) + `validate_proposals` | ✅ contract; LLM call T7 |
| §7 | Untrusted content cannot change rules | Tags only from the manifest (immutable table, doc-type/scope triggers); LLM contract has no decision fields | ✅ partially (structural); prompt isolation T7 |
| §7 | API keys never in code/logs/persisted config | Settings masking (T1); run config rejects key-like entries (model + trigger) | ✅ |
| §11 | Database script | `0001_initial_schema.sql` | ✅ |

### Not implemented yet (by design: later milestones)
- **T3:** repository layer (idempotent upsert API used by nodes).
- **T4:** knowledge pack and synthetic data.
- **T5:** ingestion and retrieval.
- **T6:** deterministic calculations and checks.
- **T7:** Groq calls and rate-limit handling.
- **T8:** CSV import with all-or-nothing validation.
- **T9:** graph nodes, routing and interrupts.
- **T10:** workflow API and identity.
- **T11:** Postman collection, performance test, legacy removal.
- **T12:** README.

### Ambiguities and decisions to confirm
1. **`node_events.step` source.** The idempotency key uses the LangGraph step number from `config["metadata"]["langgraph_step"]`; the key name is unverified until T9. If it is unavailable, T9 will derive `step` from a state counter, and the schema is unchanged.
2. **One disruption per run.** I keyed `disruptions` by `run_id`, so re-submitting the same synthetic case creates a new run rather than conflicting. The BRD does not say whether a case may be re-run.
3. **Request changes when the budget is spent.** The DB allows `awaiting_approval → manual_review` after either `reject` or `request_changes`, because the plan routes an over-budget request-changes to manual review. Under-budget request-changes resuming generation is enforced by routing logic (T9), not by a trigger.
4. **Reviewer role.** Only `supply_chain_manager` users can record decisions, including manual-review outcomes, per BRD §4 ("Supply-Chain Manager performs manual review"). The Domain Expert is consulted but does not record decisions.
5. **Trigger messages.** When several triggers reject the same statement, the reported message can vary (SQLite trigger order is unspecified). Code must rely on the rejection itself, not the exact message.
