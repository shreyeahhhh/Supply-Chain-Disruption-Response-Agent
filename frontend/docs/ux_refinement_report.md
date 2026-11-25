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

## R3. Manager decision screen

### How each requirement is met

**1. Compare without switching tabs.** The **Decisions** tab is now full width. Each plan eligible for approval is a selectable card showing:
- total cost against the approved spend limit;
- latest delivery against the required delivery date (e.g. "3 days before the required date");
- expected delivery time;
- risk (1–5);
- the orders in plain words (e.g. "600 units from Brighton Flow Systems (SUP-BRIGHTON) by Expedited air freight to Demo Plant (air)");
- the four-check result;
- the document-support result;
- the cited supporting documents, each opening the actual passage.

"Compare all plans side by side" opens the full matrix on **Response plans**.

**2. Failed checks explained with actual values** (`features/workspace/explain.ts`, new). The backend's structured violation codes are reworded using the values they carry, plus the stored supplier context:

| Code | Shown as |
|---|---|
| `SHORTFALL:700<800` | "Covers 700 of the 800 units needed (100 units short)." |
| `LATE_DELIVERY:action0:2026-12-10>2026-12-08` | "Delivery 1 arrives 10 Dec 2026, 2 days after the required delivery date (08 Dec 2026)." |
| `OVER_LIMIT:a>b` | "Costs $52,000, which is $2,000 over the approved spend limit of $50,000." |
| `CAPACITY_EXCEEDED:SUP-X` | "Orders 700 units from …, which can supply only 500 (200 units over)." |
| `NOT_ALLOWLISTED:SUP-X` | "Uses …, which is not an approved supplier" (or "a suspended supplier") |

- Evidence failures (`NO_CITED_EVIDENCE`, `TAG_MISSING`, `SUPPLIER_OUT_OF_SCOPE`, `CHUNK_NOT_USABLE:…`, …) are reworded the same way.
- Pass/fail is always the backend's. Unknown codes are shown unchanged.
- Not-eligible plans sit under "N plans are not eligible — see why", grouped into "Company checks not passed" and "Not backed by supporting documents".

**3. Eligibility and evidence support kept separate.** The backend marks a plan feasible only if all four checks pass **and** it is evidence-supported (`derive_validation_status`, BRD 5.1).
- **New label:** the UI now calls such plans **eligible for approval**, and every card and matrix shows two separate results: "Company checks: 4 of 4 passed" and "Backed by supporting documents: 8 of 8 claims backed".
- **Wording corrected from R1/R2:** wording that said eligible plans "pass every check" was changed throughout (case summary, Overview, activity titles, reasons, report section 6), because it understated the document-support condition.
- **Real-data example:** on DEMO-005, the second plan fails two checks but is "Backed" for documents. Both are shown, separately.

**4. NEXUS never chooses.**
- Nothing is preselected.
- The rank appears as a neutral "Comparison rank N" (score in the tooltip), with "information only; NEXUS does not choose a plan".
- The manager must select a plan, write a reason and confirm.

**5. Only actions the backend permits.**
- Further review lists only `pending_action.allowed_actions`.
- It states what is unavailable, e.g. "Not available for this review: search documents again. NEXUS offers only the actions that apply to this reason and to the retries remaining."
- Further-review retries are shown as "used X of Y".

**6. Consequences stated before acting.** "Record your decision" explains each option, using backend counters:
- **Approve selected plan:** records approval and produces the final report; the case is complete and this cannot be undone.
- **Request new plans:** "NEXUS drafts new plans, using your reason as guidance (drafting attempt 1 of 2 used in this round)…". When no redrafts remain, it says the case moves to further review instead.
- **Reject all plans:** no plan is selected and the case moves to further review.
- **Each further-review action** states its outcome: search again / draft new plans with a fresh set of attempts using one retry; close (no report, cannot be undone); escalate (handled outside NEXUS, no report).

**Also:**
- **Destructive actions stay secondary** (outlined) until the confirmation step, where they are filled red: Reject all plans, Close case, Escalate case.
- **A reason of at least 10 characters is still required** for every decision.
- **A visible hint** says what is missing ("To approve, select a plan and write a reason of at least 10 characters.").
- **Confirmation dialogs** show the in-progress label ("Rejecting…") and send only once.
- **After a decision:**
  - a "Your decision was recorded · Case status: …" message;
  - a toast;
  - when nothing is pending, a **Latest decision** view (decision, who, when, reason, **Open final report** when available, link to other decisions).
- **The read-only view** for other roles reads "Waiting for a Supply-Chain Manager's decision".
- **The consultation form** is relabelled "Record a Domain Expert consultation" and states that the decision remains the manager's.
- **The summary panel** no longer offers a button to the tab already open.

### Tests

| Suite | Result |
|---|---|
| Frontend (`vitest`) | **125 passed** (19 files); R3 adds 11 (`explain.test.ts` and new decision-screen tests) |
| `tsc -b` / `npm run build` / `npm audit --omit=dev` | clean / built / 0 vulnerabilities |
| Backend offline (`pytest`) | **872 passed**, 45 deselected (backend unchanged) |

New tests cover:
- **Each explanation, with real backend code formats:** shortfall, on-hand over-use, capacity, late delivery, over limit, unapproved and suspended suppliers, unknown codes unchanged.
- **Evidence-reason rewording and delivery margin.**
- **Plan cards:** "Company checks: 4 of 4" shown separately from "Backed by supporting documents"; nothing preselected.
- **All three consequences shown, plus the redraft counter.**
- **The disabled-reason hint.**
- **The outlined Reject button.**
- **A not-eligible plan explained from its violation values.**
- **Further review:** lists the unavailable actions and the escalation consequence.

Existing decision tests were updated to the new labels. Their behavioural assertions are unchanged: the exact POST bodies, no request before confirmation, reject sends no scenario id, read-only for non-managers.

### Browser verification

**Presentation stack, view-only:**
- the DEMO-001 decision screen at 1440 px and 375 px;
- the DEMO-005 Response plans matrix, with real failed-check explanations and separate document support.

**Write path on the scratch verification stack** (port 8001 / 5174, separate storage), using a new case, CASE-VERIFY-002:
1. Submitted; it reached awaiting approval with 2 eligible plans.
2. **Reject all plans:** outlined, then a filled-red confirmation restating the consequence. It was recorded, and the case moved to further review ("A manager rejected all response plans").
3. **Further review** offered only *Draft new plans*, *Close case* and *Escalate case*, and stated "Not available for this review: search documents again".
4. **Close case:** confirmed. The outcome view showed "Closed without a plan", the recorded decision, who made it, when and why.

The verification servers were stopped afterwards. The presentation data still has five official runs, with DEMO-001 awaiting approval and 0 decisions.

Screenshots are in `docs/screenshots/ux/r3/`.

## R4. Role dashboards and the Decisions page

### Design

Each role now has its own dashboard (`features/overview/OverviewPage.tsx`, rewritten). They differ in **what comes first, the primary action and the panels shown**, not only in headings. They share one "hero" pattern: a single sentence on what to know or do now, one explanation, one primary action.

| Role | Page title | Hero (first thing seen) | Primary action | Main panel | Supporting panels | Left out |
|---|---|---|---|---|---|---|
| Business User | Your disruption reports | "Nothing needs your action right now." (or, only when one of their reports failed, "N of your reports could not be processed.") plus their reports by status | **Report a disruption** | **Submitted by you**: their own cases with what happens next ("Next: a Supply-Chain Manager chooses a plan", "Plan approved · final report ready") | Recent updates on their reports | Decision queue, distributions, knowledge and system data |
| Supply-Chain Manager | Decisions waiting for you | "5 cases need your decision: 1 plan to approve and 4 further reviews." plus the most urgent case and its days remaining | **Open DEMO-003** (most urgent, straight to its decision tab) | **Decision queue**, most urgent first | Your recent decisions (with reasons); cases still being analysed | Distributions, system data |
| Domain Expert | Your consultations and documents | "N consultations have been recorded with you" / "No consultation has been recorded with you yet." plus "NEXUS does not send consultation requests or collect replies." | **Check documents** | **Consultations recorded with you** (only `consulted_user_id` = this expert), with who recorded them, when, the notes and the case's current status | Document library health; cases under further review (read-only) | Submission and decision actions |
| Compliance Reviewer | Audit overview | "N decisions recorded · N plans approved." plus "You can inspect everything; you cannot change anything." | **Open audit trail** | **Recorded decisions**: decision, case, who, when, reason | Final reports (**Open report** only when the backend reports it available); cases by status | Every action button |
| Administrator | Platform status | "All required services are ready." (or how many need attention) plus case counts | **Open System Health** | **Services** in plain words, each saying what it does; raw values under **Technical details** | Document library; cases by status; reports that could not be processed | Decision prompts |

**Urgency** (shared by the manager dashboard and the Decisions page, `derive.urgencyOrder`):
- **Order:** the earliest required delivery date first, then severity, then the oldest submission.
- **Each row shows** "Required 08 Dec 2026 · in 14 days", highlighted when 7 days or fewer remain.
- **It only orders cases;** it never ranks plans.

**Decisions page** (was "Approvals & Reviews"; the navigation label is now **Decisions**):
- One list of every waiting case, most urgent first, numbered.
- Chips to filter **All decisions / Approve a plan / Further review**, with counts.
- Each row shows the decision type, severity, the backend reason ("2 plans eligible for approval", "Fewer than two response plans are eligible for approval"), the required date and days remaining, and **Review and decide** / **Resolve review**.

### Data truthfulness (corrections 4, 6, 7)

- **"Submitted by you"** filters on the recorded `submitted_by`. The case list gained `?mine=1`, and its checkbox reads "Submitted by you".
- **Domain Expert consultations** come only from recorded consultations whose `consulted_user_id` is this user. Another expert's consultation is not shown (tested). The empty state says only recorded consultations appear.
- **Counts** are counts of returned records:
  - decisions and consultations come from the history of the 20 most recently updated cases, and the panels say so;
  - "Final report ready" appears only when a run's `report_available` is true.
- **Details are fetched only for runs a dashboard shows:** waiting decisions, the Business User's own runs, and approved plans for the Compliance Reviewer.

### Tests

| Suite | Result |
|---|---|
| Frontend (`vitest`) | **132 passed** (19 files) |
| `tsc -b` / `npm run build` / `npm audit --omit=dev` | clean / built / 0 vulnerabilities |
| Backend offline (`pytest`) | **872 passed**, 45 deselected (backend unchanged) |

The Overview tests were rewritten per role, and the Decisions test was replaced:
- **Manager:**
  - urgency order (8 Dec, 15 Dec, 20 Dec);
  - the hero sentence and the most-urgent link to the decision tab;
  - backend reasons;
  - their own recorded decisions.
- **Business User:**
  - only their submissions;
  - "Nothing needs your action";
  - next-step lines including "final report ready";
  - the failed-report prompt.
- **Domain Expert:**
  - only their own consultation (another expert's is excluded);
  - "does not send consultation requests";
  - stale document flagged;
  - no action links;
  - an honest empty state.
- **Compliance Reviewer:** decision and report counts, the audit-trail link, recorded decisions with the actor, **Open report** only when available, no actions.
- **Administrator:** readiness, plain service names, technical details collapsed, no decision queue.
- **"Dashboards differ by role":** each role's hero and first (primary) link are different.
- **Empty and error states.**
- **Decisions page:** urgency ordering (same date, so critical first), the backend reasons, and the type filter.
- **Navigation tests:** updated for the "Decisions" label.

### Browser verification (presentation stack, view-only)

- All five dashboards at 1440 px, the Decisions page, the manager dashboard at 768 px, and the Business User dashboard at 375 px.
- **Fixed during the checks:**
  - the hero now stacks below 1100 px;
  - case-list text now wraps on phones;
  - status-bar labels are no longer truncated.
- The presentation data is unchanged: five official runs, DEMO-001 awaiting approval.

Screenshots are in `docs/screenshots/ux/r4/`.

## R5. New Disruption submission experience

### Design

`features/cases/NewDisruptionPage.tsx` (rewritten) and `newDisruption.module.css` (new) replace the single form-in-a-card with a **guided four-step sheet**. It has its own composition:
- a stepper strip;
- a numbered step heading ("Step 1 of 4 · What happened?") with a one-line purpose;
- grouped fields;
- a quieter guidance column ("What happens after you submit", the secondary file-upload route).

It still uses the NEXUS tokens, buttons and field components.

| Step | Fields (exactly the backend `DisruptionSignal` 1.0; nothing invented) | Help shown |
|---|---|---|
| 1 · What happened? | Type of disruption (free text, with example chips); affected supplier; units this supplier can still deliver; affected item; severity (four choice cards, each with a meaning); description (optional) | The supplier's recorded capacity and the item's stock and protected minimum come from `/reference`. Severity explains, from the disruption procedure, that air freight is permitted only for high or critical. |
| 2 · What do you need? | Quantity needed; required delivery date (`min` = signal date, matching the backend rule); date you learned about it | "That leaves 14 days between…" (display arithmetic on the two entered dates) |
| 3 · Budget and reference | Approved spend limit (US dollars, shown back as "$50,000: the most a response plan may cost…"); case reference with an optional **Suggest a reference** (a date-time reference the user can edit) | |
| 4 · Review and submit | Every entry grouped by step, each group with **Change**; a statement that a Supply-Chain Manager decides | |

**Interactions:**
- **Labels and hints:** persistent labels; required fields marked with *; "(optional)" on the description; plain hints with examples.
- **Validation per step:** "Continue" does not advance and shows inline instructions such as "Choose the supplier affected by the disruption." or "The required delivery date cannot be before the date you learned about the disruption."
- **Field types:** number inputs for units, date inputs for dates.
- **Navigation:** values are preserved across steps, Back and errors. Focus moves to the step heading on each step. The stepper (labelled "Step N: …") lets the user return to visited steps.
- **Primary action:** one per step ("Continue to what you need", …, **Submit disruption report**). Back is a subtle action.
- **Double submission is prevented:** the mutation guard, plus the form being replaced by the progress view.
- **JSON upload is secondary:** "Have a signal file instead? Upload a signal file", with "Back to the guided form".
- **Motion:** a subtle step transition, disabled under reduced-motion preferences.

**While the backend processes the report** (the POST returns when the workflow pauses):
- **Live progress, from real backend data:** the page polls `GET /runs?case_id=` and the run's history, and shows the steps the backend has recorded (Done / In progress), the current step, and the elapsed time.
- **No progress is invented:** until the run is visible, it says only "Sending your report to NEXUS…".
- **Probe beforehand:** I verified on the scratch stack that the run and its node events are readable mid-request (visible about 9 s into a 17.9 s submission).
- **Automatic redraft:** later steps that already ran for the earlier draft are labelled "Done for an earlier draft", and the active step shows "In progress (new draft)".

**After submission:**
- the user is taken to the created case (`?submitted=1`), which shows "Your disruption report was submitted" (role-aware wording: a manager is told they can now review it) above the summary;
- the summary explains what happens next and who acts;
- a toast confirms the case status.

**Errors:**
- **Backend rejection (`invalid_input`):** "NEXUS could not accept this report", the backend's own message and code (e.g. "unknown affected supplier SUP-UNKNOWN (UNKNOWN_REFERENCE)"), "Your entries are kept…" (or "Correct the file…" in upload mode), and a link to the recorded attempt.
- **Network or 5xx:** "The report was not submitted", "Your entries are kept. Try again in a moment."

**Also:**
- a global `.sr-only` utility;
- unused styles of the old form removed from `cases.module.css`.

### Correctness

- **The submitted file is exactly the backend schema.** `buildSignal` and `validate` keep the same field rules: decimal-string spend limit, optional description, extra fields never sent. A test asserts the uploaded JSON equals `buildSignal(input)`.
- **No business rule moved to the frontend.** The only constraint added to an input is the required date's `min`, which mirrors the backend's own date-order rule. Signal Intake still validates everything.
- **Type of disruption** is free text, as in the schema (3–80 characters). The example chips only fill the field.
- **No backend file was changed.**

### Tests

| Suite | Result |
|---|---|
| Frontend (`vitest`) | **138 passed** (19 files); the submission file has 16 tests (8 new journey tests) |
| `tsc -b` / `npm run build` / `npm audit --omit=dev` | clean / built / 0 vulnerabilities |
| Backend | not run for R5: no backend files touched (`git status backend/` is clean) |

Journey tests:
- **Step blocking:** a step is blocked with instructions; entries are preserved after Back.
- **Review and submit:**
  - the review shows the entries;
  - double-clicking Submit sends **one** POST;
  - the loading view appears while the request is open;
  - the uploaded JSON matches the schema exactly;
  - the user lands on the case with the confirmation.
- **Live progress:** steps shown from mocked backend history (two Done, one In progress).
- **Automatic redraft:** labelling during a redraft.
- **Backend rejection:** the backend's message and code, entries kept, link to the recorded attempt.
- **5xx:** explained, entries kept, Submit enabled again.
- **JSON upload:** works as a secondary route.

The test utility `mockBackend` now accepts async handlers so requests can be held open.

### Browser verification

**Write path on the scratch verification stack** (port 8001 / 5174, separate storage; 5174 was confirmed to proxy to the scratch data first):
1. **Business User, empty step 1:** inline instructions appeared.
2. **Steps 1–3 filled:** the supplier capacity and stock hints and the spend-limit echo appeared; **Suggest a reference** gave CASE-20261124-1721.
3. **Review:** all entries shown, each group with Change.
4. **Submitted:** live progress showed the real steps, including an automatic redraft.
5. **Landed on CASE-20261124-1721:** the confirmation, and "3 response plans are eligible for approval… Supply-Chain Manager needs to act. No action is needed from you."
6. **Real backend rejection:** an uploaded signal with an unknown supplier showed the backend's UNKNOWN_REFERENCE message.

**Presentation stack, view-only:** the form at 1440, 768 and 375 px. Nothing was submitted.

**Afterwards:** both verification servers were stopped. The presentation data is unchanged: five official runs, DEMO-001 awaiting approval with 0 decisions.

Screenshots are in `docs/screenshots/ux/r5/`. `07-live-progress-redraft` was taken before the "Done for an earlier draft" wording fix, so it still shows the later step as "Done".

### Known limitations

- **Progress can't follow an uploaded file live.** Its case reference is only known to the backend, so the progress view says progress appears on the case once it is created.
- **Live progress shows recorded workflow steps only.** It cannot show the time remaining, because the backend does not estimate it.
- **"Suggest a reference" doesn't check for duplicates.** The backend does not require case references to be unique, so the suggestion is not checked against existing cases either.
- **Hot reload resets the form during development.** A Vite hot reload resets the form state; this does not affect users.


## R6. Disruption Cases, Knowledge & Documents, responsive layouts

Each page is laid out for its purpose. The case list is now an operational register with working views. Knowledge & Documents is a document library with shelves and a detail pane. Neither page uses the dashboard pattern.

### Disruption Cases: the case register

- **Working views as tabs, with live counts:** Needs a decision (awaiting approval and further review), Being analysed, Finished (completed, closed, escalated), Could not be processed, and All cases. The counts are taken from the backend runs after the other filters are applied.
- **Default view by role:** Supply-Chain Managers open on Needs a decision; every other role opens on All cases.
- **Find a case:**
  - Search covers the case reference, supplier, item and disruption type.
  - Filters cover severity, affected supplier and when the case was reported.
  - Submitters also get a "Submitted by you" filter, based on the backend's `submitted_by`.
- **Filters are kept in the URL** (`view`, `q`, `severity`, `supplier`, `period`, `mine`, `status`), so a view can be bookmarked or shared.
  - The dashboard's "All your reports" link now opens `/cases?view=all&mine=1`.
  - A `?status=` link from elsewhere shows a removable "Status: …" chip.
  - An active-filter row shows "N cases shown" and "Clear filters".
- **Understand and track:** the table columns are Case (with disruption type), Affected supplier, Required delivery date, Status, Severity and Last update.
  - **Required delivery date:** open cases also show "in N days", amber within 7 days and red once the date has passed.
  - **Status:** the backend status, plus a plain next-step line such as "Waiting for a Supply-Chain Manager to choose a plan", or the current NEXUS step while a case is being analysed.
  - **Sort order:** decision and analysing views sort by urgency (the same order as the Decisions page and dashboards); finished and failed views sort by most recent update.
- **Empty states explain themselves.** For example: "No case is waiting for a Supply-Chain Manager." When filters hide everything, the page offers "Clear filters".
- The header action reads **Report a disruption** and is shown only to roles that can submit.

### Knowledge & Documents: the document library

- **Library status bar:**
  - The number of documents.
  - How many are usable as evidence on the evaluated date (from the backend's `as_of`).
  - Whether a document index is active, and when it was built.
- **Check validity on a date:** the "Check validity on" date sends `?as_of=` to the backend. The page never computes validity itself; "Today" resets the date.
- **Shelves by document type:** Contracts, Procedures and Supplier policies, each with a one-line description.
  - Type tabs, search by title or document ID, and "Needs attention only (N)" (not usable, or not indexed).
  - Each document row shows its title, document ID, current version, review date and validity badge.
- **Versions:** versions are grouped by document. The current version is the newest approved one; older and unapproved versions appear in the version history.
- **Document detail** (side pane on desktop, drawer below 1100 px):
  - A validity block that says plainly whether response plans may cite the document on that date, and why not when they cannot.
  - Approval (and who approved it), in effect from, review due (relative to the evaluated date), expiry, and whether NEXUS can search it.
  - Version history.
  - **Ask a question about this document:** opens Ask Documents with a question started for the user. Nothing is sent until they press Ask. AskPage now accepts `?q=` to fill in the question without sending it.
- **The library stays read-only:** no upload, approve, retire or delete controls. The page says documents are approved and indexed through the governed ingestion process.
- **Kept out of the way:** a footer "What the document statuses mean" disclosure, and the index-build technical details inside the Technical details disclosure.

### Responsive layouts

A new `useMediaQuery` hook is used where a narrow screen needs a different structure, not only different CSS.
- **Register:**
  - Desktop: full table.
  - Tablet (≤1100 px): table cells wrap, so the table fits without scrolling sideways (checked: scroll width equals client width at 768 px), and Severity and Last update are hidden below 900 px.
  - Phone (≤760 px): cards with status, supplier, severity, next step and required date, plus "Show N more". Filters sit behind a Filters button, marked "(on)" while a filter is active.
  - On narrow screens the selected view tab is scrolled into sight.
- **Library:**
  - Desktop: shelves and detail pane side by side.
  - Below 1100 px: the detail opens in a drawer.
  - Phone: the type tabs become a 2×2 grid and the status bar stacks.
- The page width equals the viewport at 375 px on both pages (no sideways scroll).

### Data truthfulness

- Every count, status, date, validity and version comes from `GET /runs` and `GET /knowledge/sources`.
- Validity on another date is the backend's answer for that date.
- "Submitted by you" uses `submitted_by` from the backend.
- No API, schema, workflow, permission or dataset change.

### Tests

- `CaseListPage.test.tsx`, rewritten for the register:
  - The manager's default view, with counts.
  - Next-step lines.
  - Switching views and pagination.
  - Search and severity with "N cases shown" and Clear filters.
  - A `?status=` chip that can be removed.
  - A Business User's `?mine=1` view, with the "Submitted by you" toggle checked.
  - Opening a case from its row.
  - The Report a disruption action shown only to submitters.
  - The Decisions page tests in the same file are unchanged.
- `KnowledgePage.test.tsx`, rewritten for the library:
  - Shelves, rows and the library status bar.
  - The detail pane: validity explanation, approval, index, version history and the ask link.
  - Read-only.
  - "Check validity on" sends `?as_of=`.
  - Type, attention and search filters.
  - The backend error state.
  - Unit tests for `groupDocuments` (the current version is the newest approved one) and `filterDocuments`.
- **Results:** frontend 143 tests pass (19 files); `tsc -b` is clean; the production build succeeds; `npm audit` finds 0 vulnerabilities.

### Browser verification (presentation stack, view-only)

- **1440 px:**
  - Manager register on Needs a decision (5, urgency order, next-step lines).
  - Business User with "Submitted by you".
  - Library with the detail pane.
  - "Check validity on" 5 Apr 2027: the backend marks the Supply Disruption Response Procedure "Stale: review overdue", and the pane explains that plans cannot cite it on that date.
- **768 px:** the register table fits, with the selected view tab in sight; the library detail opens in a drawer.
- **375 px:** register cards, filters opened with severity Critical (URL `?severity=critical`, "1 case shown"), the library and the document drawer.
- **Data and backend:** nothing was written. Five official runs remain, DEMO-001 awaiting approval with 0 decisions. `git status backend` is clean.

Screenshots are in `docs/screenshots/ux/r6/`. `03` and `06` were taken before a spacing fix, so they show "2027· in N days" without a space before the dot.

### Known limitations

- **Approval detail is limited to what the backend registers:** status, approver, effective date, review date, expiry and version. The backend has no document owner, summary or change notes, so the library does not show them.
- **The presentation library has one version per document.** Multi-version history is covered by unit tests rather than seen in the browser.
- **Register filters run in the browser** over up to 200 runs from `GET /runs`, which has no search, severity or supplier filter of its own. This is enough for the presentation and scratch datasets.
- **Deferred to R7:** the Ask and Activity polish items from the original plan (technical metadata moved into details; a key-events toggle in Activity History) are not part of this R6 scope.


## Visual design pass: dashboards, Activity History, New Disruption, text reduction

Goal: a user should see what is happening and what to do without reading paragraphs.

### Shared visual building blocks (`src/components/viz/`)

These are small SVG/CSS components with no new dependency, in the NEXUS palette (navy, teal, semantic tones), with no gradients.
- **Pieces:** stat tiles, donut with legend, ring meter, stacked bar, step track, day-bar chart, deadline lanes and a light section heading.
- **Accessibility:** every chart has a text alternative (aria-label with the values).
- **Data:** they draw only the numbers they are given.
- **`features/overview/visual.ts`** turns backend records into chart input:
  - Status segments (distinct chart colours where both waiting states share an amber badge).
  - Case phases from the status.
  - Recorded events per day.
  - Plan counts per case.
  - Evidence coverage.
  - Workflow totals.

### Five dashboards, each built around its primary task

Every dashboard shares a compact greeting (title, name · role · date) and a navy focus band: one statement, one primary action. The detail paragraphs are gone. The compositions differ:

- **Business User ("Your disruptions"):**
  - Tiles: reported by you, with a manager, being analysed, resolved, and need correcting (shown only when there are any).
  - Case cards, each with a four-phase step track (Reported → Analysis → Decision → Outcome) taken from the backend status, plus the next step.
  - A recent-updates feed.
- **Supply-Chain Manager ("Decision centre"):**
  - Workload tiles: plans to approve, further reviews, needed within 7 days, being analysed.
  - Decision queue in urgency order, with the decision type and severity. Approvals also show plan-eligibility pips (eligible versus drafted, from the run detail).
  - Deadline lanes showing days to each waiting case's required delivery date.
  - Your recent decisions.
- **Domain Expert ("Consultations & documents"):**
  - Only consultations recorded with you, plus a one-line note that only consultations a manager records appear.
  - Cases under further review, with the backend reason.
  - Document validity ring.
  - Review-due lanes per approved document (from the backend's `as_of`).
- **Compliance Reviewer ("Audit overview"):**
  - Audit tiles: decisions recorded, plans approved, rejections, final reports ready.
  - Recorded activity over the last 14 days.
  - An audit list of recorded decisions with rationale.
  - Decision-mix donut.
  - Evidence coverage across the loaded run details: plans fully supported and cited claims passed.
  - Final reports.
- **Administrator ("Platform status"):**
  - Service health grid with an icon and state per component; technical values stay in a collapsed disclosure.
  - Cases-by-status donut.
  - Document-index ring.
  - Workflow totals from recorded history: drafting attempts, further reviews, decisions, errors.
  - Could not be processed.

### Activity History

- **Grouping:** by day (sticky day heading with event count), then by case: a case header with status badge and event count, and an icon timeline per event.
- **Event-type chips:** with icons. Types with no events are hidden.
- **Technical details switch (off by default):** hides generation attempts, token counts, applied-route events and user IDs. When off, the switch shows how many items are hidden.
  - These items are marked `technical` in `derive.ts`; nothing is removed from the data.
- Decision and consultation reasons are shown as quotations.
- The redundant "evidence evidenced" detail is dropped.

### New Disruption

- **Removed:** the long "What happens after you submit" side panel and the header paragraph.
- **Added:** a one-row visual flow (You report → NEXUS finds approved documents → Drafts and checks plans → A manager decides), and "Upload a signal file" moved into the header.
- **Layout:** the form is a single centred column (820 px).
- **Text:** step intros and field hints are shortened, and obvious hints are removed. Validation, required marking, examples and the severity rule are kept.

### Knowledge & Documents

- **Removed:** the header paragraph, replaced by a "Read-only library" marker that explains the governed ingestion process on hover.
- **Shelves:** the description lines are gone.
- **Detail pane:** the extra footnote is gone.

### Text reduced elsewhere

- **Page descriptions:**
  - Removed on Disruption cases, System Health and Ask Documents.
  - Shortened on Decisions and the submission progress page.
- **Ask Documents:** guidance cut to one line; shorter hint.
- **Case workspace:** the repeated "eligible means…" explanation is shortened in the summary and the decision screen. It still says that NEXUS does not choose a plan.

### Data truthfulness and boundaries

- Every tile, chart, pip, lane and count is a count of records returned by `GET /runs`, `/runs/{id}`, `/runs/{id}/history`, `/knowledge/sources` or `/ready`.
- Activity charts and workflow totals say which cases they cover: the 20 most recently updated cases for dashboards, 40 for Activity History.
- No backend, API, schema, workflow, permission or dataset change.
- No write path was changed, so no scratch write test was needed. The presentation data is unchanged: five runs, DEMO-001 awaiting approval with 0 decisions. `git status backend` is clean.

### Tests

- **Overview tests** were updated for the new compositions:
  - Tiles (manager workload, Business User glance, audit records).
  - The Business User's per-case progress track.
  - Deadline lanes.
  - Decision-mix and status donut alternatives.
  - The service health list.
  - The Domain Expert note.
- **Activity tests:** events are grouped per case, and a new test checks that generation metadata is hidden until the technical switch is on.
- **Knowledge test:** asserts the read-only marker.
- **CaseSummary test:** new wording.
- **Results:** 144 frontend tests pass (19 files); `tsc -b` is clean; the build succeeds; `npm audit` finds 0 vulnerabilities.

### Browser review

- **Sizes:** all five dashboards at 1440, 768 and 375 px; Activity History, Knowledge and New Disruption at desktop and phone.
- **Fixes found during review:**
  - The focus band now wraps on tablets.
  - Tiles fit four across on tablets.
  - The admin service grid is two columns on phones.
  - Case IDs no longer wrap in compact rows.
  - Name and role are no longer repeated when they are identical.
  - The Activity time column no longer wraps.
- **Width:** no page scrolls sideways at 375 px.

Screenshots are in `docs/screenshots/ux/visual/` (01–08 desktop, 09–13 tablet, 14–20 phone). `08` was taken just before two obvious field hints were removed. `20` was captured during the step fade-in, so the form appears lighter.

### Known limitations

- **Evidence coverage and "Final reports ready"** cover the run details a dashboard loads (decisions waiting plus up to 12 approved cases), not every case ever recorded.
- **Activity and workflow charts** cover the most recently updated cases (20 on dashboards, 40 on Activity History), because there is no aggregate endpoint.
- **The presentation dataset has no decisions, consultations or approved plans**, so the Compliance decision mix, final reports and the Domain Expert consultation list show their empty states. Populated states are covered by tests.
- **Still to do:** an identify-page polish and a full-journey regression including the backend suite (planned as R7) were not part of this pass.


## R7. Shell, identify page and final review

### Changes

- **Identify page:**
  - Once an account is chosen, the primary button reads **"Continue as {name}"**.
  - On phones (≤480 px) the button is full width and the role summary next to it is hidden, so neither is squeezed.
  - The "Identification only, not authentication" notice and the synthetic-environment disclosure are unchanged.
- **Ask Documents:**
  - The answer footer shows only "Documents valid on {date}".
  - The index build ID, model name and latency moved into a collapsed "Technical details" disclosure. Nothing is removed.
- **New Disruption:** the process strip now wraps, so the page no longer scrolls sideways on a tablet (it was 813 px wide at a 768 px viewport).

### Five-role journey review

A script in the browser visited each role's main pages in turn and checked three things on each one:
- no sideways scrolling (page width not greater than the viewport);
- no "could not be loaded" or error state;
- no access-denied message.

Routes covered:

| Role | Pages |
| --- | --- |
| Business User | Overview, Disruption cases, Report a disruption, DEMO-001, Knowledge, Ask, Activity |
| Supply-Chain Manager | Overview, Decisions, Disruption cases, DEMO-001 decision and plans tabs, Report a disruption, Knowledge, Activity |
| Domain Expert | Overview, Disruption cases, DEMO-001, Knowledge, Ask, Activity |
| Compliance Reviewer | Overview, Disruption cases, DEMO-001 progress and documents tabs, Activity, Knowledge, Ask |
| Administrator | Overview, System Health, Disruption cases, Activity, Knowledge, Ask |

Results:
- **375 px:** all pages pass for all five roles.
- **768 px:**
  - **New Disruption overflow:** fixed (see above) and rechecked: the page is now 753 px wide.
  - **Domain Expert on DEMO-001:** one error state appeared during the fast route-switching run. On a direct reload and a full rerun, the page loaded and every API request returned 200; the aborted requests were development double-fetches. So it was a transient load during the scripted run, not a defect. All roles then pass.
- **1440 px:** all pages pass for all five roles.
- **Role boundaries:** a Business User opening `/approvals` or `/system` is sent to Overview, and the navigation shows only that role's pages.

Earlier stages already checked the visual layouts of every dashboard, the register, the library, Activity History and New Disruption at all three sizes. This pass confirms that the full journeys work end to end.

### Final verification

- **Frontend:** 144 tests pass (19 files); `tsc -b` is clean; the production build succeeds; `npm audit` finds 0 vulnerabilities.
- **Backend regression suite:** 872 passed, 45 deselected (the integration, slow and live-LLM markers excluded by `pytest.ini`), exit code 0.
- **Data and boundaries:**
  - `git status backend` is clean.
  - The presentation dataset is unchanged: five official runs, DEMO-001 awaiting approval with 0 decisions, DEMO-002 to DEMO-005 in further review.
  - No API, schema, workflow, validation, approval or permission change was made in any refinement stage.

Screenshots are in `docs/screenshots/ux/r7/`.

### Known limitations (whole refinement)

- **Identification is not authentication.** The identity selector is clearly labelled as such; real authentication is out of scope.
- **Dashboard and activity summaries are limited.** They count the most recently updated cases (20 for dashboards, 40 for Activity History) and the run details each dashboard loads, because the backend has no aggregate endpoint. Each panel says what it covers.
- **The register filters in the browser** over up to 200 runs, because `GET /runs` has no search, severity or supplier filter of its own.
- **Some states can't be seen with the presentation data.** It has no decisions, consultations or approved plans, so those dashboard panels show their empty states in the demo. Their populated states are covered by tests.
- **The predictive delivery-delay model was not implemented**, as instructed.


## Product experience and presentation readiness

Goal: on first sight NEXUS should read as a real supply-chain intelligence product, its value clear without a long introduction, and its actual capabilities easy to find in a short presentation.

### Entry page (`/identify`)

- **Hero:** NEXUS identity, one value line ("From disruption signal to an approved, evidenced response.") and one supporting sentence. It has two actions: **Choose a role**, which scrolls to and focuses the role picker, and **How it works**.
- **Response-flow diagram:** a custom SVG (`ProcessDiagram.tsx`) traces the stages the backend actually runs: Signal → Context → Evidence → Scenarios → Validation → Decision.
  - Detail panels show "Approved documents only" (the three document types), the four deterministic checks, and the manager's decision.
  - It is structural only and shows no case data.
  - The line draws in and a dot travels along it; reduced motion turns both off.
- **"How a case moves through NEXUS":** seven steps, from Report to Report & audit, plus one line on further review.
- **Role picker:** five role cards, each with the workspace's purpose, the account name and ID, and "Continue as {name}". The Continue bar becomes sticky only once a role is chosen.
- **Honesty:**
  - One environment indicator ("Synthetic environment") and one footer line.
  - The "Identification only, not authentication" notice is kept.
  - No logos, customers, testimonials, figures or claims.

### Role switching

- The account menu lists the other four roles, so switching is one click. Each switch is verified with `GET /me` exactly as on the entry page, and the query cache is cleared. "All accounts" returns to the entry page.
- Permissions are unchanged. Checked on the scratch backend: `POST /runs/{id}/decision` from the Compliance Reviewer, Business User, Domain Expert and Administrator all return **403**, and the case stays awaiting approval.

### Role overviews

- **Supply-Chain Manager:** a new **"Plans awaiting your approval"** comparison for the most urgent approval case. For each plan it shows:
  - name and backend comparison rank;
  - cost bar against the approved spend-limit marker;
  - latest delivery date and margin to the required date;
  - risk on a five-dot scale;
  - the four checks as pass/fail pills.

  An "Eligible / All drafted" toggle shows the plans that are not eligible and why. "Open decision" goes to the decision screen. The panel states that the rank is information only and that NEXUS does not choose a plan.
- **Business User:** a **"Needs your attention"** list, shown only when a report could not be processed, with "See why".
- **Domain Expert:** an **approved-document shelf** with validity dots, next to the validity ring and review-due lanes.
- **Compliance Reviewer and Administrator:** unchanged compositions. With real records on scratch, the Compliance overview shows the decision mix, evidence coverage, the recorded-decision list and final reports (screenshot 07).

### Discoverability: "Explore NEXUS"

- **Launcher:** an **Explore** button in the header (with a small "new" dot until first opened) opens a side panel. It never opens on its own and never blocks the page.
- **Nine steps:** report a disruption, supplier and stock context, approved evidence, response scenarios, deterministic checks, manager decision, further review, final report, audit trail.
  - Each links to the real page, using actual cases from `GET /runs`: the most urgent approval case, a further-review case for "why a plan fails", and an approved case for the report.
  - When no suitable case exists, the step says so (for example, "Appears once a manager approves a plan") instead of linking anywhere.
  - Steps a role cannot perform name the role that does ("Performed by a Supply-Chain Manager; you can view it").

### Motion and interaction

- **Page changes:** a 200 ms movement-only entrance.
- **Charts:** deadline lanes, day bars and stacked bars grow in; plan-comparison cost bars grow and rows settle.
- **Hover:** role cards lift slightly on hover.
- **Never hidden:** all motion is transform-only, so content is never left invisible if animations are paused (for example, in a background tab). Reduced-motion preferences turn it all off.

### Main workflow, tested end to end on the scratch stack

Ports 8001 and 5174, separate storage; 5174 was first confirmed to serve the scratch cases.
1. Business User filled the guided form; the submission showed real recorded progress and landed on CASE-20261125-1548, awaiting approval.
2. Switched to Supply-Chain Manager through the new account menu. The overview comparison showed the scratch cases.
3. On the decision screen, selected an eligible plan, entered a reason and confirmed. The outcome read "Plan approved", with "Final report ready".
4. Opened the final report.
5. Switched to Compliance Reviewer: 4 decisions, 2 approvals, 1 rejection, 2 final reports, evidence coverage 11 of 11 plans.
6. Permission check: the four non-manager roles were refused (403).

Both verification servers were stopped afterwards.

### Responsive review

- **Entry page:** checked at 1440, 768 and 375 px.
- **Overviews:** all five, including the new comparison and the document shelf, at the same three sizes.
- **Width:** no sideways scrolling.
- **Phone header:** on phones of 420 px or narrower, the header's page label is hidden to make room for Explore. The page heading still shows where you are.

### Tests

- **New:**
  - Explore steps link real cases of the right state and never invent one.
  - Roles that cannot submit get no "report" link.
  - The manager plan comparison follows backend rank order, labels rank as information only, and the toggle reveals ineligible plans.
  - One-click role switching verifies the new account with `/me`.
- **Updated:** the account-menu wording.
- **Results:**
  - Frontend: 148 tests pass (20 files). Under the current machine load, the default worker count hit test timeouts in both the new and the previous commit, so the suite was run with `--maxWorkers=3`.
  - `tsc -b` is clean; the production build succeeds; `npm audit` finds 0 vulnerabilities.
  - Backend: 872 passed, 45 deselected (integration, slow and live-LLM markers, excluded by `pytest.ini`), exit code 0.

### Data and boundaries

- No backend, API, schema, workflow, validation, approval or permission change.
- The presentation dataset is unchanged: five official runs, DEMO-001 awaiting approval with 0 decisions, DEMO-002 to DEMO-005 in further review.
- No records were created to populate dashboards; the populated screenshots come from the scratch environment.

Screenshots are in `docs/screenshots/ux/product/`:
- 01–03: entry page and manager comparison.
- 04–07: the scratch workflow.
- 08–12: tablet and phone.

### Known limitations and unavailable capabilities

- **The identity selector is identification, not authentication.**
- **Some states can't be seen with the presentation data.** It has no approved plans, decisions or consultations, so the final report, decision mix and consultation panels appear only after a manager acts. On the presentation stack the Explore guide says "Appears once a manager approves a plan" for the report step. Approving DEMO-001 there would change an official case, so it was not done.
- **Summary limits remain:** recent-case limits for dashboards and activity, and browser-side register filters.
- **Deliberately not built:**
  - incoming consultation requests or a consultation-response workflow (they do not exist in the backend);
  - the predictive delivery-delay model.
- **The guide is not a step-by-step overlay tour.** It is a panel of links, so it never covers the interface.
