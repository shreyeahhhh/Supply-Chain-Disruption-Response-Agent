# Correction: canonical scenario distinctness

Status: implemented and verified, awaiting review. Stage 4 has not been started.

## Problem

In a live DEMO-005 run, Groq proposed "SUP-BRIGHTON 600 by air" and "SUP-BRIGHTON 300 + 300 by air". The T7 check `_require_distinct` compared action lists literally, so the two counted as distinct. Both were feasible, and the case reached manager approval with what is really one plan. The dataset expects manual review, because only one approved feasible plan exists.

## Fix

1. **Canonical plan identity** (`services/scenario_identity.py`, new). Quantities are combined per (supplier, item, logistics option) leg. Legs are sorted, and the on-hand units are included.
   - Action order, splitting a leg (600 = 300 + 300), titles, narrative and citations do **not** create a new plan.
   - A different supplier, item, logistics option, quantity per leg or on-hand use **is** a different plan.
   - This matches the deterministic calculator: purchase cost is per unit, logistics cost is per distinct (supplier, option) leg, and delivery dates depend only on supplier and option.
2. **Generator** (`services/scenario_generator.py`). `_require_distinct` is replaced by `_distinct_plans`, which keeps the first proposal of each canonical plan and drops equivalent repeats (recorded in the attempt's validation notes).
   - If fewer than two distinct plans remain, the output does not meet the BRD minimum of two scenarios.
   - In that case there is one re-ask with the error. If it fails again, `ModelOutputError` routes to manual review (`model_output_invalid`), the existing T7 contract for invalid output.
3. **Routing, as defence in depth** (`services/validation_service.py`, `graph/nodes/workflow.py`).
   - `AttemptValidation.distinct_feasible_ids` counts feasible scenarios once per canonical plan.
   - Constraint Validation's `next_step` now uses that count, so equivalent plans can never make up the two feasible scenarios required for Risk Comparison and Manager Approval, even if they somehow got past the generator.
   - Equivalent feasible scenarios are added to the regeneration feedback ("same plan as … propose a genuinely different plan"), and the node event records `feasible` and `distinct_feasible`.

**Unchanged:** every deterministic check, feasibility per scenario, the evidence rules, the comparison, the approval rules, the database triggers and the schema. Nothing depends on the LLM. The rule is stricter than before, never weaker. The existing database trigger (at least 2 feasible scenarios before approval) still applies on top.

## Tests

**New (24):**
- `tests/validation/test_scenario_identity.py` (11): split versus aggregated quantities; action order; titles and citations ignored; genuine differences (supplier, option, split across options, quantity, on-hand use); duplicate mapping; real T6 validation of DEMO-005's equivalent pair (2 feasible, **1 distinct**, giving REGENERATE at attempt 1 and MANUAL_REVIEW at attempt 2, with "equivalent_to" feedback); DEMO-001's genuinely different plans still proceed.
- `tests/llm/test_scenario_distinctness.py` (6): an equivalent pair (split, and reordered) is re-asked; a repeated equivalent pair gives `model_output_invalid`; an equivalent repeat is dropped when two distinct plans remain (no re-ask); genuine differences in option or supplier are kept.
- `tests/graph/test_distinct_routing.py` (4):
  - **DEMO-005 with the live failure mode** (Brighton 600 by air, Brighton 300 + 300 by air, and one infeasible plan) regenerates and then goes to manual review (`insufficient_feasible_scenarios`), with no comparison and no selection;
  - only equivalent plans give manual review (`model_output_invalid`);
  - **bypass test:** with generator deduplication disabled, routing still counts distinct plans (2 feasible, 1 distinct, then regenerate, then manual review);
  - DEMO-001 still reaches approval.
- `tests/unit/test_presentation_data.py` (3): the reset targets only runtime files and needs `--yes`; the official scope excludes the negative fixtures.

**Mutation check.** Removing the per-leg aggregation from `canonical_plan` fails 8 of the new tests.

| Suite | Result |
|---|---|
| Related suites (`tests/llm tests/validation tests/graph`) | pass |
| Full offline `pytest -q` | **855 passed** (831 plus 24) |
| Integration `pytest -q -m integration` | **37 passed** |
| Frontend `npm test` (unchanged code) | **48 passed** |

## Live verification (DEMO-001 to DEMO-005, `openai/gpt-oss-120b`, clean database, 90 s pacing)

| Case | Result | Attempts (Groq wait inside the budget) | Distinct feasible / feasible / scenarios |
|---|---|---|---|
| DEMO-001 | awaiting approval | 1 | 3 / 3 / 3 |
| DEMO-002 | manual review: insufficient feasible scenarios | 2 (25.3 s wait) | 0/0/3, then 0/0/3 |
| DEMO-003 | manual review: insufficient feasible scenarios | 2 (35.9 s) | 0/0/2, then 0/0/2 |
| DEMO-004 | manual review: insufficient feasible scenarios | 2 (36.0 s) | 0/0/2, then 0/0/2 |
| DEMO-005 | manual review: insufficient feasible scenarios | 2 (36.0 s) | **1/1/2, then 1/1/2: never approval** |

All five match `expected_outcomes.json`.
- **First attempt at 65 s pacing:** DEMO-005's regeneration was refused by the token-window pre-flight (`rate_limited`). It still did not reach approval. The loader default is now 90 s.
- **This live run** did not happen to reproduce the split proposal (live output varies). The exact failure mode is covered deterministically by the unit, generator and graph tests above.

## Presentation data

`docs/presentation_data.md` and `scripts/presentation_data.py`:
- `reset --yes` removes only the local runtime databases and the index;
- `seed-db` and `ingest` rebuild master data and the index;
- `load-official` submits only DEMO-001 to DEMO-005 through the HTTP API with pacing.

The negative fixtures (DEMO-006, DEMO-007) are never submitted and remain for automated tests. The local database now holds exactly the five official runs above (DEMO-001 not yet approved, for the live demonstration).

## Changed files

- `services/scenario_identity.py` (new)
- `services/scenario_generator.py`
- `services/validation_service.py`
- `graph/nodes/workflow.py`
- `scripts/presentation_data.py` (new), `docs/presentation_data.md` (new), `docs/distinctness_correction.md` (new)
- Tests: `tests/validation/test_scenario_identity.py`, `tests/llm/test_scenario_distinctness.py`, `tests/graph/test_distinct_routing.py`, `tests/unit/test_presentation_data.py` (all new)

## Limitations

- **Equivalence means the same legs.** Two plans with different legs but identical totals (for example, the same supplier by two different options) are distinct by design, because their logistics cost, dates and risk differ.
- **Dropped duplicates are noted only on the generation result.** They are not stored as a separate database field; adding one would need a schema change, which this correction avoids.
- **Pacing.** Live runs still depend on the Groq account's 8,000 tokens per minute. The loader paces for it, but heavy concurrent use (for example Q&A during loading) can still produce `rate_limited` reviews.
