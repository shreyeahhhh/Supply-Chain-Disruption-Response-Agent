# NEXUS UX refinement: implementation report

This report follows the approved plan (`docs/ux_refinement_plan.md`, approved with corrections), one section per stage. Throughout:
- the backend, API contracts, workflow, permissions and presentation dataset are unchanged;
- every state, figure and check still comes from the backend.

## R1. Foundations

### Changes

**1. Shared display vocabulary:** `src/lib/vocabulary.ts` is the single source of customer-facing wording. `lib/status.ts` and `features/workspace/labels.ts` re-export it, so every existing screen picks it up.

- **Statuses**, each with a label, a colour, who acts next and a one-sentence meaning:

  | Backend status | Label | Colour |
  |---|---|---|
  | `awaiting_approval` | Awaiting manager approval | amber |
  | `manual_review` | Needs further review | amber (was red) |
  | `in_progress` | Being analysed | |
  | `completed` | Plan approved | |
  | `closed` | Closed without a plan | |
  | `escalated` | Escalated outside NEXUS | |
  | `failed` | Could not be processed | red |

- **"Final report ready"** is a separate `REPORT_READY` state, shown only when the backend reports `report_available`. It is never inferred from the status.
- **Workflow stages:** plain names and descriptions, for example "Check plans against company rules". The backend name (e.g. "Constraint Validation") is kept for technical details.
- **Further-review reasons:** plain wording, for example "Fewer than two response plans passed every check".
- **The four deterministic checks** ("Enough units", "Arrives by the required delivery date", "Within the approved spend limit", "Approved suppliers only") are kept **separate** from evidence support ("Backed by supporting documents").
- **Terms:**
  - expected delivery time (lead time);
  - required delivery date (deadline);
  - position in comparison / comparison rank (never a recommendation);
  - supporting document;
  - approved supplier;
  - submitted by you.
- **Plan-drafting attempt triggers and outcomes:** plain wording.

**2. Button rules** (`components/ui/Button.tsx`, `ui.module.css`):
- a `dangerOutline` variant for destructive actions in normal views (filled `danger` is reserved for confirmations);
- `loadingText` to show the action in progress ("Approving…") while clicks are blocked;
- tap targets of at least 40 px on touch screens;
- the documented hierarchy (one primary per view).

**3. `ActionBar`:** buttons paired with a visible, screen-reader-announced reason when the main action is unavailable.

**4. Double-submission guard:** `ConfirmDialog` sends the action once per opening, even on a double click, and accepts a `busyLabel`.

**5. Technical details disclosure:** `Disclosure` / `TechnicalDetails` (`components/ui/Disclosure.tsx`), a native `<details>`, collapsed by default.

**6. Wording aligned with the vocabulary:**
- activity-feed titles, e.g. "Sent for further review after 'Check plans against company rules'", "Plan approved", "New plans requested";
- Overview labels for managers and Business Users;
- workspace banner text and colour;
- timeline state labels;
- the further-review reason in the workflow tab.

Layout changes are left to R2–R6.

### Ownership check (correction 4)

`GET /runs` has no server-side submitter filter. However, every run records `submitted_by`, which the backend sets from the identity that submitted the case (`graph/runner.py`, `submitted_by=actor_id`). "Submitted by you" is therefore backed by data when filtered client-side. The UI words it as *submitted by*, never as ownership.

### Tests

| Suite | Result |
|---|---|
| Frontend (`vitest`) | **107 passed** (17 files); R1 adds 12 |
| `tsc -b` / `npm run build` / `npm audit --omit=dev` | clean / built / 0 vulnerabilities |
| Backend offline (`pytest`) | **872 passed**, 45 deselected (backend unchanged) |

New tests pin the corrections:
- **Vocabulary:**
  - no jargon in status, stage or reason labels;
  - "Plan approved" is distinct from "Final report ready";
  - expected delivery time is separate from the required delivery date;
  - no "recommend" or "suggested order" anywhere;
  - four checks kept separate from evidence support;
  - further review is amber.
- **Button:** shows its loading label and blocks clicks; the outline-danger variant exists.
- **ActionBar:** the hint is announced.
- **Technical details:** collapsed by default.
- **Confirm dialog:** sends once on a double click.

Existing tests that asserted old wording were updated to the new labels; none were removed.

### Browser verification (presentation stack, view-only)

The new status labels and amber colour were checked:
- in the case list (desktop and mobile);
- on the Business User and manager Overviews;
- on the case header and banner;
- in the workflow timeline (plain stage names, at 768 px);
- in the Activity History titles.

Screenshots are in `docs/screenshots/ux/r1/`.

### Known interim issues (addressed in later stages)

- The Overview's full case table now scrolls sideways because of the longer status label. The table moves off the Overview in R4.
- The mobile case list needs a sideways scroll to reach the status (R6).
- The further-review actions still say "Regenerate scenarios" and use a filled-red Escalate (R3).
- Workspace layout, tab names and technical details placement (R2).
