# Design: Recovery Advisor (for approval)

**Status:** approved and implemented (25 Nov 2026). **Baseline:** BRD v1.3.

**Decisions taken (§13):** v1 covers `insufficient_feasible_scenarios` only; a revised report reuses the **same case reference**, accepted once the original case is closed or escalated; the combined date-and-limit option is included, computed only when neither single change works; the knowledge pack stays at three documents.

**Implementation:** `backend/services/recovery_search.py` (deterministic stage), `backend/services/recovery_advisor.py` (model stage, validation, orchestration), `backend/db/migrations/0004_recovery_analyses.sql`, `backend/persistence/repositories/recovery.py`, the two routes in `backend/routers/workflow_routes.py`, and `frontend/src/features/workspace/RecoveryPanel.tsx`. Tests: `backend/tests/graph/test_recovery_advisor.py`, `backend/tests/api/test_api_recovery_advisor.py`, `frontend/src/features/workspace/RecoveryPanel.test.tsx`; Postman folder 8.

**Differences from the proposal below:**
- The quantity option reports the largest quantity that **two** distinct plans can cover. Where only one plan can (DEMO-003: 800 units), that maximum is shown as information under "Changes that would not help on their own".
- The DEMO-004 quantity option shows 800 units for two plans; the single best plan within $30,000 reaches 822 units.
- Status `not_required` is stored when no option is available (no model call is made).

## 1. Problem

When fewer than two distinct plans pass the four checks, NEXUS redrafts, then opens a further review (`insufficient_feasible_scenarios`). Today the manager learns *that* no plan works, but not **what it would take** to make one work. Their only options are to draft again (usually the same failure), close or escalate.

The Recovery Advisor answers the manager's next question:

> "What is the smallest change that would give me at least two compliant plans, and does company policy allow that change?"

## 2. Principles (unchanged NEXUS rules)

- **It suggests; it never acts.** The advisor never relaxes a rule, changes a case, selects a plan or alters workflow state. Every eligible plan still comes only from the normal workflow and its four checks.
- **Numbers are deterministic.** Every figure (cost, dates, quantities, required limits) is computed by the existing calculator and checks (`scenario_calculator.calculate`, `constraint_service.run_checks`), applied to a hypothetical copy of the case.
- **The model interprets policy, with citations.** The model judges each option against the run's retrieved, approved passages. Every judgement must cite a usable passage (schema-restricted chunk IDs, re-checked in Python). It cannot change any number.
- **Hypothetical options are labelled as such.** They are never shown as plans eligible for approval.
- **Everything is recorded.** Analyses are stored append-only for audit.

## 3. Where it sits

- **On demand only.** An analysis runs when a Supply-Chain Manager clicks *Analyse recovery options*. It is not a graph node, so the predefined LangGraph (8 BRD nodes plus 2 control nodes) and its routing are untouched.
- **Available for** runs in `manual_review` with reason `insufficient_feasible_scenarios`. That is where the question arises: the evidence was fine, but no compliant plan fits. Other reasons are out of scope for v1. Evidence reasons have their own retry path; a rejection means compliant plans existed.
- **Not a decision.** It doesn't count as a further-review action, uses no further-review retry, and doesn't record a manager decision.

```mermaid
flowchart LR
  MR["Run paused in manual review<br/>(insufficient_feasible_scenarios)"] --> BTN["Manager: Analyse recovery options"]
  BTN --> DET["1 · Deterministic search<br/>(calculator + four checks on hypothetical cases)"]
  DET --> LLM["2 · Policy assessment<br/>(Groq, strict schema, cited passages)"]
  LLM --> VAL["3 · Python validation<br/>(citations, numbers, overrides)"]
  VAL --> DB[("recovery_analyses<br/>append-only")]
  VAL --> UI["Options shown in Further review<br/>(hypothetical, not approvable)"]
  UI --> ACT["Manager uses existing actions:<br/>close / escalate / draft again<br/>or prepares a revised report"]
```

## 4. Stage 1: deterministic search

**Inputs:**
- the run's disruption;
- master data (`CaseContext.from_repositories`);
- which suppliers and freight modes have usable supporting evidence. This uses the same rule scenario generation uses (`ScenarioGenerator.allowed_options`, `evidence_validator.supporting_chunks`), so the advisor never suggests something the evidence couldn't back.

**Candidate plans:**
- **Structure:** all on-hand stock above the reorder level, then each evidence-backed alternate supplier either unused or assigned one freight option.
- **Quantities:** filled cheapest unit price first, up to capacity. Plans that leave a chosen leg unused are discarded.
- **Size:** with today's data that's 15 candidates. Each is exact: `calculate()` then `run_checks()`.
- **Honest limitation:** this is a representative candidate set, not every possible quantity split. It is exhaustive over supplier and freight choices, and cheapest-first is cost-optimal for a given set of legs.

**Distinctness:** the existing `scenario_identity.proposal_identity`.

**Relaxations evaluated.** Each is computed as the minimum value that yields **at least two distinct plans** passing all four checks, holding the other constraints fixed:

| Dimension | How it's computed | Notes |
|---|---|---|
| **Spend limit** | Sort candidates that pass stock, date and allowlist by total cost. Required limit = cost of the 2nd plan; also report the cheapest | Hypothetical case: `approved_spend_limit_cents = X`, re-checked |
| **Required delivery date** | Sort candidates that pass stock, spend and allowlist by latest delivery. Required shift = days from the current required date to the 2nd plan's date | Re-checked with the new date |
| **Quantity** (partial coverage now) | Maximum units deliverable on time within the limit from approved, evidence-backed sources | Means the business accepts a shortfall; reported as units and percentage |
| **Combined** | Smallest spend limit if the date is also moved, when neither alone suffices (bounded search over date shifts of 0–14 days) | Only if the single-dimension options fail |
| **Unapproved suppliers** (diagnostic) | Plans that would pass only if a not-approved or suspended supplier were used | **Always "not permitted"** (master data plus policy §2). Shown so the manager sees why the obvious fix is off-limits |

**Output per option (deterministic facts):**
- an option ID;
- the dimension;
- the current and required values;
- the two best resulting plans: suppliers, freight, units, total cost, latest delivery, risk, check results.

**Spike results on the official cases** (real calculator and checks):

| Case | Finding |
|---|---|
| DEMO-004 ($30,000 limit) | Cheapest compliant plan **$38,000**; two plans need **$41,500**; or **800 of 1,000 units** within the limit; 2 plans would pass only with an unapproved supplier |
| DEMO-003 (required 8 Dec) | **+2 days** gives two plans; or **800 units** on time |
| DEMO-002 (1,500 units) | No limit or date change helps. Maximum **1,300 units** from approved sources; 21 plans need unapproved suppliers |
| DEMO-005 (800 by 8 Dec) | One plan passes; **+2 days** gives a second |

## 5. Stage 2: policy assessment by the model

**Input** (delimited, with untrusted text in `<evidence>` blocks as elsewhere):
- the deterministic options, as IDs and facts;
- the run's usable retrieved passages: the spend-approval section (POL-SUPPLIER-003 §3), the allowlist section (§2), and the procedure sections on stock, freight and delivery dates (SOP-DISR-001 §3–§6).

**Strict output schema** (per-run enums, `additionalProperties: false`):

```json
{ "assessments": [ {
    "option_id": "<enum of option IDs>",
    "policy_status": "permitted | requires_new_authorisation | not_permitted | not_addressed",
    "explanation": "<= 400 chars, no new numbers",
    "citations": ["<enum of usable chunk IDs>"]
} ] }
```

**What the model is asked to judge:** what the approved documents say about each change.

Expected results with the current pack:
- **Spend limit:** POL-SUPPLIER-003 §3 says the total must not exceed "the approved spend limit stated in the disruption notice" → `requires_new_authorisation`: a revised notice with a higher approved limit.
- **Later date:** SOP §6 requires every counted unit to arrive by the required date → `requires_new_authorisation`: the business must agree a new date.
- **Partial quantity:** SOP §6 → `requires_new_authorisation`: the business accepts a shortfall.
- **Unapproved supplier:** §2 forbids orders → `not_permitted`.

**Python validation** (the model can't override facts):
- Every `option_id` exists, and each option is assessed exactly once.
- Every citation is a usable chunk of this run. Any status other than `not_addressed` needs at least one citation.
- **Number guard:** every number in `explanation` must appear in that option's deterministic facts; otherwise the explanation is rejected and replaced by "Policy assessment unavailable".
- **Deterministic overrides:** the unapproved-supplier option is always `not_permitted`, whatever the model says. No option can be marked `permitted` if it changes a value the policy ties to an approved notice (spend limit, required date, quantity). Such cases are downgraded to `requires_new_authorisation`, and the downgrade is recorded.
- **Model failure** (rate limit, provider error, invalid output): the analysis is still stored and shown with the deterministic options and status `assessment_unavailable`. Nothing is guessed.

## 6. Persistence (migration `0004_recovery_analyses.sql`, additive)

`recovery_analyses` (STRICT; append-only triggers on UPDATE and DELETE):

| Column | Meaning |
|---|---|
| `run_id`, `review_seq`, `analysis_seq` | Primary key; FK to `manual_review_cases` |
| `requested_by` | Manager user ID (FK `users`) |
| `options_json` | Deterministic options and their plans (`json_valid`) |
| `assessment_json` | Validated model output, overrides and their reasons, or null |
| `assessment_status` | `assessed` / `assessment_unavailable` |
| `llm_model`, `index_build_id`, `created_at` | Configuration and timestamp for audit |

A trigger allows inserts only while the review case is open with reason `insufficient_feasible_scenarios`.

## 7. API

| Method and path | Roles | Behaviour |
|---|---|---|
| `POST /runs/{run_id}/recovery-analysis` | Supply-Chain Manager | Runs both stages and stores the analysis. Returns 201 with the analysis. 409 if the run isn't in an eligible further review. Rate-limited to one analysis per review case per 2 minutes |
| `GET /runs/{run_id}/recovery-analyses` | all roles | Analyses for the run, newest first (read-only) |

`GET /runs/{id}/history` gains an additive `recovery_analyses` list, so Activity History and Compliance can show them. Existing fields are unchanged, and the Postman collection gains the new requests.

## 8. Frontend

**Further review tab → "Recovery options" panel:**
- **Before analysis:** a short explanation and an *Analyse recovery options* button (managers only; other roles see stored analyses, read-only).
- **After analysis:** one card per option, showing:
  - the change needed (for example, "Spend limit $30,000 → $41,500");
  - the two resulting plans, with cost, delivery and risk;
  - a policy badge (*Requires new authorisation*, *Not permitted*, …) with the explanation and citation chips that open the passage drawer.
- **Labelling:** a clear header: *Hypothetical options. They are not plans eligible for approval, and nothing changes until a revised report is submitted.*
- **Revised report:** a *Prepare revised report* action for options needing new authorisation. It opens *Report a disruption* pre-filled with the case and the changed value. The user still reviews and submits.
- **Reference handling:** the same case reference is accepted only after this case is closed or escalated (the duplicate-protection policy). The form shows that rule. Decision for you below.

## 9. Demonstration moment

On WALK-102 (spend limit $30,000):
1. Open *Further review* and click *Analyse recovery options*. It takes about 5 s: one model call.
2. NEXUS shows:
   - **Cheapest compliant plan: $38,000. Two plans need $41,500.** *Requires new authorisation* (policy §3: the total must not exceed the approved limit in the disruption notice).
   - **Or 800 of 1,000 units within $30,000.** *Requires new authorisation*: the business must accept a shortfall (procedure §6).
   - **Dunmore would be cheaper:** *Not permitted* (policy §2: failed quality audit).
3. Say: "NEXUS didn't lower the bar. It worked out exactly what would have to change, checked those changes against policy, and handed the choice back to the manager."

## 10. Tests

- **Unit, deterministic stage:** the spike numbers above for DEMO-002 to DEMO-005. Every option's plans re-verified with `run_checks`. Distinctness. Evidence availability respected, for example no air freight when severity forbids it.
- **Unit, validation:** citation outside the run → rejected; a number in the explanation not among the facts → rejected; a `permitted` status on a notice-bound change → downgraded; the unapproved-supplier option is always `not_permitted`.
- **Graph and API:**
  - 409 outside eligible reviews;
  - 403 for non-managers on POST; read access for all roles on GET;
  - 201 and persistence;
  - append-only triggers;
  - the analysis changes no run status, decision, selection or retry count;
  - the scripted LLM covers the happy path, invalid output and a rate limit (`assessment_unavailable`).
- **Live (`live_llm`):** one analysis on a DEMO-004-style case.
- **Postman:** the new requests, positive and negative.
- **Frontend:** the panel, labelling, citations and pre-filled revised report.

## 11. What it will not do

- It won't approve, select, or mark anything eligible.
- It won't change the case, its limits or dates, or the workflow.
- It won't suggest unapproved suppliers as permissible.
- It won't invent policy: `not_addressed` is a valid answer.
- It won't run automatically or spend model calls unasked.

## 12. Honest assessment of the AI depth it adds

- **What's genuinely new:** model reasoning that maps a quantified gap to written policy and to the kind of authorisation needed, with citations. A rule table can't do that without hard-coding the policy.
- **The limit:** with a three-document pack the policy judgements are simple and fairly predictable. The value grows with richer documents, for example an exceptions or escalation procedure with approval thresholds. Adding such a document would change the approved knowledge pack, so it is a separate decision for you (§13, item 4).

## 13. Decisions needed before implementation

1. **Scope:** v1 covers `insufficient_feasible_scenarios` only. Also include `manager_rejected`?
2. **Revised report reference:** pre-fill the **same reference**, accepted after this case is closed or escalated, or a **suffixed reference** (`WALK-102-R1`), accepted immediately?
3. **Combined relaxation (date + budget):** include in v1, or keep v1 to single-dimension options?
4. **Knowledge pack:** keep the current three documents (recommended for v1), or later add a synthetic exceptions and approval-threshold section, in the walkthrough pack only, to make the policy reasoning richer?

**Estimated effort:** about 2–3 days. Steps:
- backend: deterministic stage, model stage, migration, API and tests;
- frontend: the panel and its tests;
- Postman and documentation updates (README, ARCHITECTURE);
- a live check on scratch data.

The official dataset is untouched. The walkthrough needs a re-prepare only if you want the demo to show a stored analysis.
