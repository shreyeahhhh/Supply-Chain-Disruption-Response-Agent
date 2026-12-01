# Change-request playbook

The evaluation gives 10 of 50 marks to **"Change Request Implementation & Adaptability: ability to understand and implement the given change request efficiently without breaking the existing solution."** Expect a change to be given on the spot. This page tells you where each likely change lives, how to make it safely and what to say while you do it.

## 1. How to handle any change request (say this out loud)

1. **Restate it in one sentence** and confirm: "So a plan must also … , and a plan that doesn't is not eligible. Right?"
2. **Classify it** (§2): no code, a small code change, or a schema change. Say which and why.
3. **Start with a test** that fails today and should pass after the change.
4. **Make the change in one place.** Rules live in `backend/services/`, the workflow in `backend/graph/`, the screen in `frontend/src/features/`.
5. **Run the safety net:** the focused test, then the full suite (`pytest -q`, about 80 s; `npm test`, about 90 s). "If anything I didn't mean to change breaks, these tests tell me."
6. **Show it working** in the app or through the test output, and say what you would do next in a real project (migration, docs, review).

**Rule of thumb:** a new rule should be **off by default** (or neutral) and switched on deliberately. Rehearsal showed why: switching a 70% supplier-concentration rule straight on changed the outcome of 20 existing tests, because several prepared plans lean on one supplier. That's the tests doing their job; you decide whether the old expectations should change, not the code.

## 2. Changes that need no code (show these first if they fit)

| Request | Where | Time |
|---|---|---|
| Fewer or more redrafts, further-review retries, model time budget, reasoning effort, another approved model | Administrator → **System Health → Settings**; saved as a new version with a reason; new cases only | 1 min |
| A new or renewed policy document | Register the draft in `backend/knowledge_drafts/` (PDF built with `scripts/build_knowledge_pack.py`, entry in `manifest.json`, `checksums.json`), then the Domain Expert approves it in **Knowledge & Documents**; the index rebuilds | 10–15 min |
| Add or deactivate a user, change someone's role | Administrator → **System Health → Users** | 1 min |
| Change the evidence threshold | `RETRIEVAL_MIN_SIMILARITY` in `backend/.env` (restart). Top-k and the embedding model are fixed by the BRD | 2 min |

## 3. Code changes, most likely first

### 3.1 A new business rule, quick path (rehearsed: 7 lines, all 932 tests pass)

*Example request:* "No single supplier may provide more than 70% of the demand."

- **Where:** `backend/services/constraint_service.py`, inside the closest existing check (quantity rules → `check_stock`, date rules → `check_lead_time`, cost rules → `check_spend_limit`, supplier rules → `check_supplier_allowlist`). Give the rule **its own violation code** so it's visible and auditable.
- **Rehearsed diff:**

  ```python
  MAX_SUPPLIER_SHARE = 1.0  # share of demand one supplier may cover (1.0 = rule off)

  # in check_stock, before the SHORTFALL check:
  for supplier_id, qty in figures.quantity_by_supplier.items():
      if demand and qty > MAX_SUPPLIER_SHARE * demand:
          violations.append(f"SUPPLIER_CONCENTRATION:{supplier_id}:{qty}>{int(MAX_SUPPLIER_SHARE * demand)}")
  ```

- **Test** (create a new file, e.g. `tests/validation/test_supplier_concentration.py`): off by default; with `monkeypatch.setattr(cs, "MAX_SUPPLIER_SHARE", 0.5)` a plan of Brighton 600 + Caldera 400 fails with `SUPPLIER_CONCENTRATION:SUP-BRIGHTON:600>500`. Use the helpers `results`, `proposal`, `context` and the IDs `B`, `C`, `ROAD` from `tests/validation/test_calculator_and_checks.py` and `tests/validation/conftest.py`.
- **Screen text (optional, 3 lines):** add a `case "SUPPLIER_CONCENTRATION"` to `explainViolation` in `frontend/src/features/workspace/explain.ts`. Without it the raw code is shown, which is safe but less friendly.
- **Switch on:** set the constant (or move it to `Settings` and the Administrator's list). Then run the full suite and review which expected outcomes change.
- **Time:** 20–30 minutes including tests. **Say:** "Every plan, from the model or from the Recovery Advisor, goes through these same checks, so the new rule applies everywhere at once, and the model can't get around it."

### 3.2 A fifth separate check, full path (about 2 hours; describe it, don't attempt it live)

The database enforces exactly four checks, so a separate fifth check touches:
- `models/enums.py` (`CheckName`) and `models/domain.py` (the "all checks present" validator);
- a new migration `backend/db/migrations/0006_….sql` that rebuilds `constraint_results` (its `CHECK (check_name IN …)`) and the feasibility triggers that count `= 4` / `<> 4` in `0001_initial_schema.sql`. Never edit an applied migration;
- `services/constraint_service.py` (`run_checks`), `services/recovery_search.py` (`ALL_CHECKS`);
- the frontend: `src/api/types.ts` (check union), `src/lib/vocabulary.ts` (`CHECK_ORDER`, `CHECK_LABELS`), `features/workspace/explain.ts`;
- tests that assert four checks (`tests/validation/*`, `src/lib/vocabulary.test.ts`).

**Say:** "Live, I'd add it inside the closest check with its own code, which is what you just saw. As a product change, it becomes its own check with a migration, because the database itself guarantees that a plan is only eligible when every check has passed."

### 3.3 Change the ranking weights (10 minutes)

- `backend/services/comparison_service.py`: `DEFAULT_WEIGHTS = {"cost": 0.4, "lead_time": 0.3, "risk": 0.3}` (must sum to 1). Stored with each comparison (`weights_json`), so old cases keep the weights they were ranked with.
- Tests: `tests/validation/test_golden_and_comparison.py` (expected ranks), then the full suite. Update the README's workflow table (0.4 / 0.3 / 0.3).
- **Say:** "Ranking is information only; it never selects a plan."

### 3.4 Change the risk score (15 minutes)

- `backend/services/scenario_calculator.py`: risk = quantity-weighted mean of (supplier risk + freight option risk) / 2. Inputs come from `backend/data/suppliers.csv` and `logistics_options.csv`.
- Tests: `tests/validation/test_calculator_and_checks.py`, `test_golden_and_comparison.py`.

### 3.5 A new field on the disruption report (45–60 minutes)

*Example:* "Capture the customer order number."
- `backend/models/signal.py` (`DisruptionSignal`, strict schema; make it optional so existing signals still validate) and `to_disruption`;
- `models/domain.py` (`Disruption`); the insert in `persistence/repositories/runs.py` writes the model's fields generically (`to_db_row`), so it needs no change;
- migration `0006_….sql`: `ALTER TABLE disruptions ADD COLUMN …` (additive; SQLite allows this without a rebuild);
- frontend: `src/api/types.ts`, `features/cases/NewDisruptionPage.tsx` (the `STEPS` field lists and the input), the review step;
- tests: `tests/api/test_api_workflow.py`-style submission with and without the field; `NewDisruptionPage.test.tsx`.

### 3.6 Add something to the final report (20–30 minutes)

- Built in `backend/graph/nodes/workflow.py` (`_build_report`); shown in `frontend/src/features/workspace/ReportTab.tsx`. The report is stored once, after approval, so new fields appear on reports approved after the change.

### 3.7 Change who may do what (15 minutes for an existing role)

- Backend: the `require_roles(...)` on the route in `backend/routers/*.py`; frontend: `CAPABILITY_ROLES` in `frontend/src/auth/permissions.ts` (the UI only hides; the backend enforces).
- Tests: `tests/api/test_api_identity.py` (role matrix), the page's frontend test.
- **A brand-new role** is a schema change (the `users.role` CHECK and governance triggers): about 2–3 hours. Propose mapping it to an existing role first.

### 3.8 When air freight is allowed, or any document-based permission (15 minutes)

- The condition lives with the document, as a section tag condition in `backend/knowledge_pack/manifest.json` (`applicable_severities`, for example air freight only for high or critical), checked by `services/evidence_validator.py`. Change the manifest, re-ingest (`python cli.py ingest`), run `tests/validation/test_evidence_rules.py`.
- **Say:** "Permissions come from approved documents, not from code, so the policy owner can change them."

## 4. Commands

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q tests\validation          # rules, calculator, ranking (seconds)
.\.venv\Scripts\python.exe -m pytest -q                           # full default suite (~80 s)
.\.venv\Scripts\python.exe -m pytest -q -m integration            # real embeddings and FAISS (~50 s)
cd ..\frontend
npm test                                                          # ~90 s
npm run typecheck
```

Work on a branch (`git switch -c cr-<name>`) so the demo state is never at risk, and restart the backend after a backend change.

## 5. Don'ts

- Don't edit an applied migration; add `0006_…`.
- Don't change `backend/data/cases/expected_outcomes.json` or golden fixtures to make a test pass without saying why the expected behaviour changed.
- Don't let the model enforce a rule. Rules are code; the model only proposes.
- Don't change the walkthrough database during the talk; reset it afterwards if you demo a change there.
