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

## R2. Case workspace

### Changes

**1. Case summary panel** (`features/workspace/CaseSummary.tsx`, new). It replaces the two banners and is the first thing every role sees on a case.

- **The label is "What happens next"** while someone must act, "What is happening" while NEXUS is working, and "Outcome" once the case is finished.
- **The headline and explanation are built only from backend values:**
  - **Awaiting approval:** the backend's count of plans that pass every check, plus "NEXUS does not choose a plan".
  - **Further review:** the plain reason, its explanation, the recorded counts (e.g. "In the last attempt, 1 plan passed every check"), and **only the currently allowed actions** from `pending_action.allowed_actions`.
  - **Being analysed:** the current step.
  - **Plan approved:** the selected plan title and the recorded approver and time.
  - **Closed or escalated:** the recorded decision and its reason.
  - **Could not be processed:** the backend error.
- **Who acts:**
  - "You (Supply-Chain Manager) need to act" for the manager;
  - "Supply-Chain Manager needs to act. No action is needed from you." for other roles;
  - "No one needs to act" otherwise.
- **One primary action, only for roles allowed to take it:**
  - **Review plans and decide** / **Resolve further review** for the manager;
  - **Open final report** when the report exists;
  - a secondary **View the response plans** for other roles on cases awaiting approval.
- **"Final report ready"** is a separate badge shown only when the backend reports `report_available`, distinct from the "Plan approved" status.
- **Key facts:** required delivery date, quantity needed, approved spend limit, affected supplier, severity.
- **Live updates:** while the backend reports a run as in progress, the case re-reads every 5 s. Its history is keyed on the run's last update, so "Current step" is always the backend's.

**2. Tabs:** **Summary · Response plans · Supporting documents · Progress · Decisions / Further review · Final report**.
- The decision tab appears only when a decision is pending or recorded.
- **Final report** appears only when the backend reports it available.
- Old links (`?tab=overview|workflow|evidence|scenarios`) still work through aliases; a link to a tab that does not apply falls back to the summary.

**3. Summary tab:**
- "The disruption" in plain labels (required delivery date, quantity needed, units the affected supplier can still deliver).
- A "Stock position" panel.
- "Data quality notes".
- The source file, case ID and run under **Technical details**.
- Suppliers and delivery options collapsed into "Show 5 suppliers and 3 delivery options", using "Approved supplier / Not an approved supplier / Suspended" and "Expected delivery time".

**4. Progress tab:**
- Each step has its plain name, a one-line description and a plain state ("Completed", "Sent for further review", "Not reached yet", "Waiting for the manager").
- Decisions and further reviews appear in plain words, with who, when and why.
- The raw event log (step numbers, backend node names, routes) and the plan-drafting attempts (budgets, tokens, rate-limit waits) are under **Technical details**.

**5. Supporting documents tab:**
- Documents are grouped by topic ("Using alternate suppliers", "Expedited air freight", …), each with its search result ("Supporting document found").
- Each document shows its name, version, section and page, its validity, and **Read passage**, which opens the actual text.
- A header shows "6 of 6 topics backed", from the backend's results.
- Search round, query codes, ranks, scores and tags are under **Technical details**.

**6. Final report:**
- Section titles in plain words ("Approved response plan", "Supporting documents", "Checks against company rules", "Other plans that passed every check").
- Evidence support stays **separate** from the four checks ("Backed by supporting documents (checked separately for each material claim)").
- "Comparison rank N" is shown, never a recommendation.
- Provenance moves under **Technical details**.

### Tests

| Suite | Result |
|---|---|
| Frontend (`vitest`) | **114 passed** (18 files); R2 adds 7 summary tests |
| `tsc -b` / `npm run build` / `npm audit --omit=dev` | clean / built / 0 vulnerabilities |
| Backend offline (`pytest`) | **872 passed**, 45 deselected (backend unchanged) |

New summary tests cover:
- the backend plan count and "does not choose";
- the further-review reason, recorded counts and only the allowed actions;
- the approved plan and approver from the recorded decision;
- the current step;
- one primary action for the manager only;
- "No action is needed from you" for other roles;
- "Final report ready" shown only when the backend reports it.

Two existing tests were updated:
- **The report section titles changed.**
- **"Report not shown before approval":** the Final report tab is now absent before approval; the test still asserts that no report request is made.

### Browser verification

**Presentation stack, view-only:**
- **Manager on DEMO-001:** "2 response plans pass every company check…", "You need to act", **Review plans and decide**.
- **Manager on DEMO-005:** plain reason, the recorded count, and the three allowed actions.
- **Business User on DEMO-005:** "No action is needed from you", the Progress tab and the Supporting documents tab.
- **Domain Expert:** no decision controls.
- **Administrator:** a read-only further-review tab.
- **Tablet:** the manager's summary.

**Scratch verification stack** (port 8001 / 5174, separate storage):
- **Compliance Reviewer on the completed CASE-VERIFY-001:** "Outcome · Plan approved: '…'", approver and time, a separate **Final report ready** badge, **Open final report**, and the report with Technical details. Checked on desktop and mobile.
- **Afterwards:** both verification servers were stopped. The presentation data still has its five official runs, with DEMO-001 awaiting approval.

Screenshots are in `docs/screenshots/ux/r2/`.

### Remaining for later stages

- The **Response plans** tab content and the **Decisions / Further review** panels (including the read-only text "Awaiting manual review" and the review action labels) are rebuilt in R3.
