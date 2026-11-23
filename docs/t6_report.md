# T6 report: deterministic validation, evidence rules and comparison

Date: 2026-11-23 · Branch `brd-v1.3-backend` · Python 3.12.10

**Scope:** deterministic backend validation only.
- **No LLM calls:** no live Groq calls were made (the exposed key must not be used until rotation is confirmed).
- **Not built:** scenario generation (T7), LangGraph nodes and routing (T9) and API endpoints (T10).
- **Purely additive:** no existing file was modified, and every T1–T5 test still passes.

---

## 1. Files

| File | Purpose |
|---|---|
| `backend/services/case_context.py` | `CaseContext`: disruption + item + suppliers + logistics from the DB; case-specific capacity (affected supplier uses the signal's remaining capacity) |
| `backend/services/scenario_calculator.py` | `ProposalInput` (adapters for validated LLM output and golden fixtures); `calculate()`: per-supplier aggregation, per-action delivery dates, shipment legs, purchase/logistics/total cost, lead time, risk; missing data recorded, never raised |
| `backend/services/constraint_service.py` | The four mandatory checks: `check_stock`, `check_lead_time`, `check_spend_limit`, `check_supplier_allowlist`, `run_checks()` (always all four, fixed order); violation codes identical to `expected_outcomes.json` |
| `backend/services/evidence_validator.py` | Per-claim evidence validation: validity status, manifest tag, doc type, supplier scope (contract restrictions), mode scope, **severity condition**; per-action citations; narrative-claim membership |
| `backend/services/comparison_service.py` | Deterministic ranking of **feasible scenarios only**, data-derived rationale with evidence IDs; never selects |
| `backend/services/validation_service.py` | `validate_scenario()`, `ValidationService.validate_attempt()` (≥ 2 proposals, independent validation, atomic persistence via T3), `next_step()` (BRD rule for < 2 feasible), regeneration feedback |
| `backend/tests/validation/conftest.py` + 4 test modules | 95 tests |
| `backend/tests/integration/test_validation_with_retrieval.py` | 8 tests with real T5 retrieval (real MiniLM) |
| `docs/t6_report.md` | This report |

**Commit:** see the final section.

---

## 2. Requirements mapped to BRD v1.3

| Requirement (T6 brief) | BRD | Implementation |
|---|---|---|
| Four deterministic checks with defined input, threshold and pass/fail rule | §5.1, §5.2 Constraint Validation | `constraint_service`: stock (requested supply = on-hand + full proposed quantities ≥ demand, on-hand ≤ available, every supplier's aggregated quantity ≤ case capacity, item matches), lead time (every action's delivery ≤ required-by), spend (total cost ≤ approved limit, integer cents), allowlist (every supplier `approved`). Each returns observed, threshold and violations |
| A violation is any failed check; failed check ⇒ infeasible | §5.1, §13 | `derive_validation_status` (T2) applied in `validate_scenario`; DB trigger re-checks on persist |
| LLM never decides feasibility, overrides results or selects | §5.2, §7 | Only `ProposalInput` IDs, quantities and refs reach validation; all numbers computed from case data; status derived, never passed in; comparison never selects; selection exists only via a manager approve decision (T3/T2) |
| Air freight only for high/critical | §5.1 (SOP evidence), §7 | `evidence_validator._supports`: the SOP s5 tag's `applicable_severities` (approved manifest) must include the case severity, otherwise `SEVERITY_NOT_PERMITTED:{severity}`. Retrieving the chunk alone never authorises air freight |
| Supplier-specific constraints (approval, suspension, contract restriction, capacity) | §5.1, §9 Supplier | Allowlist check (approved vs `not_approved`/`suspended`); contract scope (`alternate_supplier_sourcing` scoped to SUP-BRIGHTON, SUP-CALDERA) → `SUPPLIER_OUT_OF_SCOPE`; capacity per supplier per case (affected supplier = signal's remaining capacity) |
| ≥ 2 scenarios, each validated independently; every check recorded with result and evidence | §5.1, §5.2, §9 ConstraintResult | `validate_attempt` refuses < 2 proposals; each scenario gets 4 `ConstraintResult`s + `EvidenceCheck`s + cited chunks, persisted atomically |
| Feasibility, ranking and selection separate | §5.2 | `response_scenarios.validation_status` / `comparisons` / `scenario_selections` (T2/T3); `compare()` refuses infeasible input and emits no `selected` field |
| < 2 feasible → regeneration or manual review; no relaxation | §5.2, §6, §13 | `next_step(feasible, attempt, max)`: ≥ 2 → comparison; else regenerate while the budget remains, else manual review. No code path alters thresholds or statuses; DB blocks `awaiting_approval` without ≥ 2 feasible |
| Evidence validity (expired, not-yet-effective, superseded, stale, below threshold) | §5.2, §7 | Only T5 status `usable` can support a claim; anything else gives `CHUNK_NOT_USABLE:{status}` |
| Missing evidence is not a claim | §7 | No citation → `NO_CITED_EVIDENCE`; narrative claims without refs are labelled "Not Evidenced: model assumption" and never count as support |
| Untrusted content cannot change rules | §7 | Tags, scopes and conditions only from the approved manifest; document text plays no part in validation |
| Golden cases reproduced by the implementation | §11 Testing, §13 | `test_golden_and_comparison.py`: every golden scenario of DEMO-001…005 run through the real code and compared field by field with `expected_outcomes.json` |

---

## 3. Test results

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest                  # 511 passed, 28 deselected (416 before T6 + 95 new)
.\.venv\Scripts\python.exe -m pytest -m integration   # 28 passed (20 before T6 + 8 new)
```

### Golden reproduction (official MVP cases only: DEMO-001…005; DEMO-006/007 stay negative fixtures)
All 13 golden scenarios are run through `validate_scenario` and compared against `expected_outcomes.json`:
- requested supply, quantity per supplier, delivery dates, shipment legs, purchase/logistics/total cents;
- each check's pass/fail **and exact violation list**;
- per-action evidence support, `evidence_supported` and feasibility.

**All 13 match.** The feasible set per case also matches: DEMO-001 {G1, G2}; DEMO-005 {G2}; DEMO-002/003/004 none. The same outcomes are reproduced again with **real T5 retrieval**, where proposals cite the chunks actually retrieved for each case (integration, 5 cases).

### Isolated constraint failures (only that check fails)

| Check | Tests |
|---|---|
| Stock | shortfall (`SHORTFALL:700<1000`); aggregated capacity E1 (`CAPACITY_EXCEEDED:SUP-BRIGHTON`, observed 1,000, not capped); affected supplier zero remaining capacity E7; on-hand over-allocation E6; item mismatch; golden DEMO-002 G1–G3 |
| Lead time | `LATE_DELIVERY:action1:2026-12-10>2026-12-08`; golden DEMO-003 G1–G2 |
| Spend | `OVER_LIMIT:3800000>3000000`; golden DEMO-004 G1–G2 |
| Allowlist | suspended (SUP-EASTLAKE) and not approved (SUP-DUNMORE), with status in the detail; golden DEMO-001 G3, DEMO-005 G1/G3 |
| Boundaries | delivery on the required date passes / one day later fails; spend at the limit passes / 1 cent over fails; stock exactly at demand passes / 1 unit short fails |

### Combined failures
- **All four at once:** SUP-EASTLAKE 900 by sea in DEMO-004 → capacity, late (2026-12-17), USD 35,700 > 30,000, suspended.
- **Two at once:** SUP-DUNMORE 800 by sea → lead time + allowlist.
- **Four checks plus evidence:** golden DEMO-001 G3 and DEMO-005 G1/G3 also fail evidence (supplier outside contract scope).
- **Fail-closed:** a missing supplier record fails all four checks with `MISSING_DATA:supplier:…`; an unknown logistics option fails lead time and spend; a missing inventory record fails stock.

### Severity (air freight)
| Test | Result |
|---|---|
| Low and medium severity, air actions with correct citations | **rejected** (`SEVERITY_NOT_PERMITTED:low` / `:medium`), while all four checks pass |
| Low severity citing **every** chunk in the pack | still rejected |
| Road freight at low/medium | supported |
| Air at high/critical | supported |
| DEMO-001 at medium severity | G1 feasible, G2 (air) infeasible → one feasible → `regenerate` |
| Same with real retrieval (low and medium) | G1 feasible, G2 infeasible |

### Evidence rules
- **Supplier outside contract scope:** DUNMORE and EASTLAKE fail with `SUPPLIER_OUT_OF_SCOPE`.
- **Affected supplier:** needs no alternate-sourcing evidence.
- **Invalid evidence statuses:** stale evidence (DEMO-006 dates, and real retrieval) and every non-usable status (expired, not-yet-effective, superseded, below threshold, unapproved) are rejected.
- **Foreign chunk:** a chunk not in this run's evidence is rejected.
- **Loose citations:** negatives N1–N6 (air without an air chunk, mode outside scope, supplier outside scope, background tags, per-action citation, on-hand tag) all fail.
- **Narrative claims:** an invalid ref fails the claim; unreferenced claims create no check.
- **No material claim:** a scenario with no material claim is not evidence-supported.

### Comparison and routing
- **Ranking:** DEMO-001 G2 ranks first (score 0.4), G1 second (0.6), with a rationale citing evidence.
- **Refusals:** comparison refuses infeasible input, fewer than two scenarios and invalid weights; ties are broken by scenario ID.
- **`next_step`:** checked against 7 combinations, including attempt budget exhaustion → manual review.

### Persistence (real SQLite through T3)
- **Records:** every scenario stores 4 constraint results, its evidence checks and cited chunks.
- **Infeasible detail:** an infeasible scenario keeps its violation (`NOT_ALLOWLISTED:SUP-EASTLAKE`) and evidence failure (`SUPPLIER_OUT_OF_SCOPE`).
- **Replays:** re-running validation with new timestamps writes nothing twice.
- **Minimum proposals:** fewer than 2 proposals are refused.

---

## 4. Proof that infeasible scenarios cannot be approved or selected

`test_validation_persistence.py::test_infeasible_scenario_cannot_be_compared_approved_or_selected` (real DB) checks each layer:

| Layer | Attempt | Result |
|---|---|---|
| Comparison service | include the infeasible DEMO-001 G3 in `compare()` | `ValueError: only feasible scenarios can be compared` |
| Database (comparison) | store a ranking containing the infeasible scenario | `ConstraintViolationError` (trigger `comparisons_feasible_only`) |
| Database (approval) | manager approves G3 while the run is awaiting approval | `ConstraintViolationError`; **no decision row and no selection** (atomic rollback) |
| Database (status) | flip G3 to `feasible` after validation | `ConstraintViolationError` (validated scenarios immutable) |
| Positive control | approve feasible G1 | decision recorded, selection = G1 |

**Too few feasible scenarios** (`test_insufficient_feasible_cannot_reach_approval`): DEMO-004 yields 0 feasible.
- `next_step` returns `regenerate`, or `manual_review` once the budget is spent.
- The DB rejects moving the run to `awaiting_approval`.
- The regeneration feedback lists the exact violations.

---

## 5. Unresolved assumptions, limitations and deviations
1. **No live LLM.** Validation is exercised with golden proposals and hand-built proposals; the T7 Groq generator will feed `ProposalInput.from_wire`. No live API test was made, per your instruction.
2. **`next_step` is a policy helper.** It encodes the BRD rule, but the actual routing (incrementing attempts, entering manual review) is wired in T9.
3. **Severity rule is manifest-driven.** If a future document version granted air freight without a severity condition, air would be permitted. That is the intended behaviour (the approved document is the authority), but it depends on Domain-Expert manifest accuracy.
4. **Contract scope applies to sourcing only.** Alternate sourcing is restricted to the contract's named suppliers. The affected supplier itself needs no sourcing evidence, and its usable capacity is the signal's `affected_supplier_remaining_capacity` (plan A14).
5. **Risk score and weights are fixed design choices.** Quantity-weighted (supplier + option risk) / 2 is deterministic but not calibrated against real outcomes. The ranking weights (0.4/0.3/0.3) are a module constant with a parameter override, not yet a setting.
6. **Single item.** As in T4, all suppliers supply one item, and supplier capacity is per supplier.
7. **Assumption labels at write time.** Assumptions/trade-offs without refs are stored with the label "Not Evidenced: model assumption"; their display is a T10/frontend concern.
8. **Deviations from BRD v1.3:** none identified. Nothing relaxes a mandatory check, and DEMO-006/007 remain negative-test fixtures.
