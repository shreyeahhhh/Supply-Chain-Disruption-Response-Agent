# T9 report: LangGraph workflow

Status: complete, awaiting review. T10 (API) and frontend work have not been started.

## 1. Summary

The workflow is a compiled LangGraph `StateGraph` with the eight mandatory BRD v1.3 nodes plus the `manual_review` and `controlled_error` control nodes. It has:

- conditional routing that is a pure function of node results;
- a genuine `interrupt()` and resume for manager approval and manual review;
- SQLite checkpointing (`SqliteSaver` on `checkpoints.db`), keyed by `thread_id = run_id`.

The nodes orchestrate only. Evidence retrieval and assessment (T5), scenario generation through Groq (T7), the four checks with evidence validation and feasibility (T6), deterministic ranking (T6) and persistence (T3) are all called through their existing services.

**No T0–T8 file was modified.** T9 adds new files only.

## 2. Changed files (all new)

Graph:
- `graph/deps.py`: injected services (repositories, settings, T5 retrieval, T7 generator, T6 validation, clock).
- `graph/errors.py`: `InputValidationError`, `BlockingDataError`, `GuardViolation`, `RequestRejected`.
- `graph/serialization.py`: JSON-only conversion of the T5 retrieval outcome and T6/T7 proposals for checkpoints.
- `graph/nodes/supplier_context.py`: deterministic data flags (blocking / warning).
- `graph/nodes/workflow.py`: the ten node implementations.
- `graph/review_policy.py`: the manual-review allowed actions from plan §10.
- `graph/instrumentation.py`: node events, current node, history, mapping exceptions to routes.
- `graph/routing.py`: the edge table from plan §7.4 and the routers.
- `graph/builder.py`: graph assembly, checkpointer and recursion limit.
- `graph/runner.py`: `start`, `snapshot`, `decide` and `review`, with validation before every resume (the seam the API will use in T10).

Tests:
- `tests/support/graph.py`: harness (real DB and services, deterministic embedder, scripted LLM, restart helper, corrected-SOP builder).
- `tests/graph/*.py` (8 files, 76 tests).
- `tests/integration/test_graph_real_retrieval.py` (7 tests).
- `tests/live/test_graph_live.py` (1 opt-in live test).

## 3. BRD mapping

| BRD v1.3 requirement | Implementation | Evidence (tests) |
|---|---|---|
| §5.2 Signal Intake | file type, content type, ≤ 64 KB, UTF-8, JSON object, `DisruptionSignal` schema, supplier and item exist; persists `disruptions` | `test_invalid_input_ends_in_controlled_error_with_a_run_error` (10 cases), DEMO-007 |
| §5.2 Supplier Context | loads item, suppliers and options; applies the remaining capacity from the signal (A14); data flags (§4) | `test_supplier_context.py` (13) |
| §5.2 Policy Retrieval | T5 `RetrievalService` with the relevance plan, top-3, persisted; fully evidenced → generation, otherwise manual review | DEMO-006, real-retrieval integration |
| §5.2 Scenario Generation | T7 eligibility gate, then `ScenarioGenerator.generate` (strict schema, one re-ask); attempt row with trigger; outcome recorded | `test_intake_and_model_failures.py` |
| §5.2 Constraint Validation | T6 `ValidationService.validate_attempt` (four checks, evidence, persistence) and `next_step` | official cases |
| §5.2 Risk Comparison | T6 `compare` over the feasible scenarios stored in the DB; persisted; never selects | `test_risk_comparison_ranks_feasible_scenarios_only_and_never_selects` |
| §5.2 Manager Approval | `interrupt()` with no writes before it; approve, reject or request changes, re-validated after resume | `test_approval_routing.py` |
| §5.2 Reporting | guard (approval row, selection, current attempt, feasible, status); deterministic evidence-linked report | `test_safeguards.py`, DEMO-001 |
| §6 shared state | `graph/state.py` (T2), JSON-only values (checked with `LANGGRAPH_STRICT_MSGPACK=true`) | `test_state_is_plain_json_and_secrets_never_reach_storage` |
| §6 / §11 fewer than 2 feasible → regenerate, then manual review | `next_step`; trigger `auto_retry_insufficient_feasible`; feedback carried into the next prompt | DEMO-002 to DEMO-005 |
| §11 approval required; rejection routing | approve → Reporting; reject → manual review; request changes → regenerate or manual review | `test_approval_routing.py` |
| Manual review retry or close (plus escalate) | fresh budgets, retry limit, hard bound of 6, correction-gated retrieval retry | `test_manual_review.py` (7) |
| §10 reliability / §13 under 60 s | controlled errors keep the process up; DEMO-001 reaches the pause in 0.07 s with real MiniLM and a scripted LLM, and in 35.9 s with live Groq | integration and live tests |

## 4. Supplier Context data flags

Each flag has the shape `{code, severity, entity, entity_id, field, detail, routing}`. Detection is a pure, deterministic function, `assess_supplier_context`.

| Code | Severity | Entity / field | Routing |
|---|---|---|---|
| `AFFECTED_ITEM_NOT_FOUND` | blocking | inventory_item / affected_item_id | `controlled_error` |
| `AFFECTED_SUPPLIER_NOT_FOUND` | blocking | supplier / affected_supplier_id | `controlled_error` |
| `NO_LOGISTICS_OPTION` | blocking | logistics_option | `controlled_error` |
| `REMAINING_CAPACITY_EXCEEDS_MASTER_CAPACITY` | blocking | supplier / affected_supplier_remaining_capacity | `controlled_error` |
| `NO_ALTERNATIVE_SUPPLIER` | warning | supplier | continue |
| `CONTRACT_REF_NOT_APPROVED_SOURCE` | warning | supplier / contract_ref | continue |

- **Blocking flags** raise `BlockingDataError`. The run goes to `controlled_error`: status `failed`, a `run_errors` row with code `BLOCKING_DATA_FLAG`, and the flags in the error. Retrieval is never run and the LLM is never called.
- **Warnings** are recorded in state, in the `supplier_context` node event detail and in the final report, and the run continues. Dependent checks fail closed later in T6, and T7 never offers unusable data.
- **Never flagged**, because they are valid states (A11, A18): zero capacity, zero remaining capacity for the affected supplier, stock below the reorder level, suppliers that are not approved or are suspended.

Assumptions (the BRD is silent here):

1. **Blocking issues end the run** (`failed`) instead of opening a manual review. The manual-review reason vocabulary is fixed by the T2 schema (adding one would need a migration). A data problem is also fixed by correcting master data, which T8 makes immutable and additive, followed by a new run of the same disruption; that is supported.
2. **A remaining capacity above the recorded capacity is blocking.** Using an inflated capacity could make an infeasible plan pass the stock check, so this fails closed.
3. **A missing alternative supplier is only a warning.** On-hand stock and the affected supplier's remaining capacity may still cover demand; T6 decides feasibility.

## 5. Routing, safeguards and idempotency

**Edge table** (plan §7.4, tested exactly):
- Every node can route to `controlled_error`.
- An unknown route value fails closed to `controlled_error`.
- `reporting` is reachable only from `manager_approval/approve`.
- `manager_approval` is reachable only from `risk_comparison/ok`.
- `risk_comparison` is reachable only from `constraint_validation/ok`, which requires at least two feasible scenarios.

**Safeguards**, each enforced in three places: the runner (before resume), the node (after resume) and the database (triggers).

| Safeguard | Runner | Node | DB |
|---|---|---|---|
| No unsupported scenarios | – | generation refuses unless retrieval is fully evidenced; T7 offers only evidenced IDs | evidence and feasibility triggers |
| No approval without passing validation | approve only a feasible scenario of the current attempt | `_check_approval_answer` re-reads feasibility from the DB | `only a feasible scenario can be approved` |
| Risk Comparison never selects | – | comparison has no selection field; status → `awaiting_approval` | `comparisons_feasible_only`, `Comparison` model forbids `selected` |
| No report before approval | – | reporting guard | `reports_rules`, `workflow_runs_to_completed` |
| Manual review: allowed actions only | recomputed now | recomputed on re-execution | decision trigger checks the stored action set |

Removing a safeguard is caught by the tests. Turning off the reporting guard, the approval feasibility re-check, the review allowed-action check or the evidence gate makes the graph suite fail.

**Interrupt, resume and idempotency**
- `manager_approval` performs **no writes before `interrupt()`**.
- `manual_review` performs only idempotent writes before it: the status transition and the review case keyed by `review_seq`.
- Decisions are keyed by `interrupt_id(run, kind, seq)` and `UNIQUE(run_id, interrupt_id)`. `decision_seq` is reused from an existing row, so a replay is a no-op.
- `node_events` uses `config["metadata"]["langgraph_step"]` as its key. I confirmed on 1.2.24 that an interrupted node re-executes with the same step, so a resumed node keeps a single event row.
- **Crash recovery.** If the process dies after the decision write but before the checkpoint advances, the run stays paused. The runner then accepts only an identical resubmission (anything else gets 409), and the re-executed node writes nothing new.

## 6. Manual review and regeneration

- **Envelope and current actions.** The `manual_review_cases.allowed_actions_json` column stores the *envelope*: close and escalate always; retries only while `retries_used < MAX_MANUAL_REVIEW_RETRIES`; never `regenerate` for an evidence reason. The actions *currently allowed* are recomputed from the knowledge state when the case opens, when the node re-executes on resume, and by the runner before resuming. This is what lets a correction made **during** the pause enable `retry_retrieval`.
- **Evidence reasons.** `retry_retrieval` is allowed only if the knowledge fingerprint changed since the case opened **and** a pre-check passes. The pre-check is a non-persisting dry run of the same T5 query plan, which must now be fully evidenced. This was tested end to end:
  - DEMO-006 is stale, so only close and escalate are offered.
  - An approved SOP v2 (rendered by the project's deterministic PDF builder) is ingested, so `retry_retrieval` is offered.
  - The run then goes through retrieval round 2, generation and approval, and the report cites only SOP **v2**.
  - A "correction" that is still stale leaves only close and escalate.
- **Generation reasons.** `regenerate` is offered if the evidence is unchanged since the last round. If the knowledge changed, only `retry_retrieval` is offered.
- **`context_budget_exceeded`.** Only close and escalate are offered, since the same prompt would be refused again. This is an assumption; the plan's list did not name this reason.
- **Fresh budgets.** Each retry writes a `generation_budgets` row (`manual_review_retry`, referencing the decision), sets `grants_new_budget=1` on the decision, resets the attempt counter and increments `retries_used`.
  - Tested with DEMO-002: three budgets, six attempts (the hard bound), triggers in order, six distinct prompts.
  - On the third review only close and escalate remain.
- **Close and escalate.** Both are terminal. The decision records the action, actor, rationale and timestamp; the case is resolved; there is no selection and no report; the DB treats the run as immutable.

## 7. Official cases and failure paths (offline, scripted LLM returning the documented golden proposals)

| Case | Result |
|---|---|
| DEMO-001 | Paused at approval (`next == ("manager_approval",)`), no selection or report. 2 feasible scenarios; G2 (air) ranks first, as in plan §8.6. Approving the rank-2 scenario completes the run. All eight BRD nodes appear once each, in order. The report has 4 checks and per-action citations (doc, version, page, section, chunk, score). |
| DEMO-002 / 003 / 004 / 005 | 2 LLM calls (initial, then `auto_retry_insufficient_feasible`, carrying feedback in the prompt). The feasible counts match the documentation (0, 0, 0, 1 per attempt). Each ends in manual review (`insufficient_feasible_scenarios`) with no comparison and no selection. Offered actions: regenerate, close, escalate. |
| DEMO-006 (fixture) | `stale_source`, **zero** LLM calls and zero attempts; only close and escalate. |
| DEMO-007 (fixture) | `controlled_error` (`SCHEMA_INVALID`), no disruption row, status failed. |

Other failure paths covered:
- **Intake:** wrong extension, wrong content type, over 64 KB, not UTF-8, malformed JSON, non-object JSON, extra field, date order, unknown supplier, unknown item. Each ends in `controlled_error` with a `run_errors` row and no stack trace.
- **LLM:** provider error, timeout, rate limited beyond budget, context budget exceeded → manual review with the matching reason. The attempt outcome is recorded, no scenarios are stored, and there is no immediate retry or fallback. Invalid output twice → `model_output_invalid` after one re-ask. Invalid then valid → proceeds. Regenerate after a provider error reaches approval. No eligible supplier → manual review with no LLM call and no attempt.
- **Approval:** reject → `manager_rejected`. Request changes → regeneration with the manager's comments in the prompt and the trigger linked to the decision; a second request at the budget limit → `request_changes_budget_exhausted`. Invalid requests are rejected before resume:
  - an infeasible scenario, a missing scenario, another run's scenario or a previous attempt's scenario → 409;
  - a short rationale, an unknown decision, or a scenario ID sent with reject → 422;
  - an expert → 403;
  - an inactive or unknown user → 401;
  - the wrong pause kind or a resolved pause → 409;
  - an unknown run → 404.
- **Bypass:** a resume that skips the runner is refused by the node, which routes to `controlled_error` with no selection, no report and no decision.
- **Restart:**
  - Paused at approval or at manual review, then **every connection is closed** and the DB, checkpointer and graph are reopened on the same files. The run then resumes to completion or to close.
  - Row counts in 18 tables equal those of an uninterrupted control run: one approval event row, one decision and one report.
  - Crashes simulated after the approval decision write, and after a review decision write, are recovered with no duplicate decisions, selections, budgets or reports.
- **Unexpected exception:** `controlled_error` with code `UNEXPECTED_ERROR`; the stack trace goes only to the server log.
- **Secrets:** the sentinel API key never appears in the app DB bytes, the checkpoint DB bytes, the state or the run config.

## 8. Test commands and results (run from `backend/`)

| Suite | Command | Result |
|---|---|---|
| T9 graph | `.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q tests/graph` | **76 passed** (also passes with `LANGGRAPH_STRICT_MSGPACK=true`) |
| Full offline (T1–T9) | `.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q` | **719 passed**, 41 deselected (643 after T8, plus 76) |
| Integration | `.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q -m integration` | **35 passed** (28 plus 7 new: five official cases, DEMO-006 and the 60 s check with real MiniLM and FAISS) |
| Live graph (opt-in) | `.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q -s -m live_llm tests/live/test_graph_live.py` | **1 passed** (run once; §9) |

## 9. Live end-to-end observation (DEMO-001, `openai/gpt-oss-120b`, real MiniLM)

`LIVE_GRAPH`: status `awaiting_approval` after **35.9 s**, then approved and completed.

- **Attempt 1:** 3,499 prompt / 1,384 completion tokens, 5.1 s. It produced fewer than 2 feasible scenarios, so the graph **automatically regenerated** with feedback.
- **Attempt 2:** 3,611 / 2,460 tokens. Its 30.7 s includes the T7 pre-flight wait for the 8,000-tokens-per-minute window. It produced 3 feasible scenarios, followed by comparison, the approval pause, the approval and the report.

This shows the regeneration path working with the live model inside the 45 s generation budget and under 60 s overall. The output contained no key (scanned).

## 10. Deviations, assumptions and limitations

1. **Scenario rows are written by Constraint Validation, not Scenario Generation.** T6's `ValidationService.validate_attempt` persists scenarios, actions, checks and evidence checks in one transaction. Reusing it as is (no duplicated persistence) means Scenario Generation keeps the validated proposals in state and records the attempt and its outcome.
2. **`awaiting_approval` is set at the end of Risk Comparison** (the DB trigger requires the comparison and at least 2 feasible scenarios). This keeps Manager Approval free of writes before its interrupt, as the plan requires.
3. **Blocking data flags end the run** (`failed`) instead of going to manual review (§4).
4. **Manual-review action set.** The stored set is the envelope; the currently allowed actions are computed dynamically (§6). The evidence pre-check is a dry-run retrieval rather than separate per-reason checks.
5. **`graph/runner.py`** contains the pre-resume validation from plan §11.3 as the seam for T10. HTTP routes, the `X-User-Id` header and response bodies are T10 and are not implemented. `RequestRejected.status` carries the intended HTTP code.
6. **Restart is simulated in-process.** Every connection and the compiled graph are closed and rebuilt on the same files. A separate-OS-process restart is covered only for a minimal graph (T1 `test_stack_smoke.py`).
7. **Crash inside Scenario Generation.** If the process dies after the LLM call but before the node completes, the re-executed node calls the model again (proposals are not persisted before validation). The attempt row is idempotent; a different outcome on the second call would conflict and end in a controlled error. This is a known limitation.
8. **Offline graph tests use a scripted LLM** behind the real `ScenarioGenerator`, so routes and feasibility come from T5 and T6. The live model is exercised by the opt-in live test (§9) and the T7 live suite. Live outcomes vary between runs, as §9 shows.
9. **The scripted LLM picks valid evidence chunks itself.** It represents a well-behaved model. Mis-citation handling is covered by the T6 evidence tests (N1–N6) and the T7 post-validation tests.

## 11. Commit

See `git log` for "T9: LangGraph workflow". The hash is given in the review message.
