# NEXUS UX refinement: review and proposed plan

> **Approved with corrections.** Lead time is shown as "Expected delivery time" and the deadline as "Required delivery date". The comparison rank is shown as "Position in comparison" or "Comparison rank", never as a suggestion. "Plan approved" and "Final report ready" are distinct states. "Submitted by you" relies only on the recorded `submitted_by`. The four deterministic checks stay separate from evidence support. Domain Experts see only consultations actually recorded with them. All summaries and explanations use actual backend values.

This is a review of the frontend after Stage 5, written for a customer-facing release. It is based on the code, the Stage 1–5 screenshots, and a fresh browser walk-through of all five roles against the presentation data (view-only).

**Scope:** presentation only. No backend, API, workflow, validation, permission or dataset change is proposed. Nothing here requires a backend change; the one place where the backend constrains the experience (Domain Expert consultations) is called out.

**Standard:** a first-time customer knows where they are, what the system is telling them, and what to do next.

---

## 1. Usability problems, ranked by severity

### High: blocks understanding or the main task

**H1. No "what happens next" for most roles.**
- A case opens on raw data: the validated signal table and supplier master data.
- The banner says "In manual review · Fewer than two feasible scenarios" with a **View details** button. For a Business User this leads to a panel they cannot act on.
- No screen states in plain words who acts next or what the user should do.

**H2. Internal vocabulary on customer screens.** Examples users see today:
- workflow node names: *Signal Intake, Constraint Validation, Risk Comparison, Controlled Error, Control paths*;
- *Budget 1 · attempt 2*, token counts, *step 8 interrupted*;
- query IDs (*Q-ALT*), *Retrieval round 1 · top-3*, retrieval scores;
- *Allowlist*, the *Source file DEMO-005_allowlist.json*;
- chunk-style references (*CTR-AURORA-2026 v2 §3*) without saying they are documents;
- *Rank 2 · score 0.70*, *LLM*, *index build*, *embedding*.

The evidence and governance meaning is valuable, but the wording is engineering wording.

**H3. The Overview repeats the same data four times and has no clear focus.**
- The five cases appear as KPI tiles, a side list, a full filterable table (five filters) and distribution bars, for every role.
- The page does not answer "what should I do now?"

**H4. A manager's decision is split across two tabs.**
- Plans are compared on *Scenarios*, but chosen on *Decision*, so the manager switches back and forth.
- Validation results read as raw values ("2026-12-12 · limit 2026-12-15", "1000 · limit 1000"), so a failure has to be decoded.
- Approve stays disabled with no message saying what is missing.

**H5. Status vocabulary and colour are inconsistent.**
- The same state is named "Manual review", "In manual review", "under manual review" and "Paused for review" on different screens.
- "Awaiting approval" also appears as "waiting for manager decision".
- *Manual review* is red, the error colour, which reads as "something broke" to a Business User. It means "a person needs to look at this".

### Medium: slows users down or causes doubt

**M6. Button hierarchy is inconsistent.**
- Page headers carry two or three buttons of near-equal weight (*Review queue · Ask documents · New disruption*).
- *Reject* is filled red next to the primary *Approve*; *Escalate case* is filled red inside a list.
- The account screen says only **Continue**.
- Disabled buttons never say why.

**M7. Overviews don't match roles.**
- **Domain Expert:** the tiles show "Evidence issues 0" and "Usable documents 3/3". Consultations already recorded with them are in the history data but not shown.
- **Compliance Reviewer:** sees "Nothing needs your attention" plus the operational queue, with no direct route to recorded decisions and reports.
- **Administrator:** the Overview half-duplicates System Health.

**M8. The case workspace has six equal-weight tabs.**
- *Report* shows an empty state until approval.
- *Workflow* opens straight into engineering detail.

**M9. Tables put low-priority columns first.**
- Item code and demand take space in the case list.
- Supplier names wrap to four lines in the supplier table.
- The Knowledge table needs a few pixels of horizontal scroll at 1440 px.

**M10. The New Disruption form reads like a data schema.**
- Labels: *Affected supplier remaining capacity*, ID format rules, and an *Upload JSON* mode given equal prominence.
- During processing (about 40 s) the user sees only "running", with no sense of progress.

**M11. Activity History mixes business events with system steps.**
- Token counts, nine categories, and "Manager decision applied to the workflow" sit next to real business events.

### Low: polish

- **L12. Mobile crowding:**
  - The Overview filter rows wrap.
  - The header is tight.
  - The case tab bar scrolls without a visible hint.
- **L13. Small inconsistencies:**
  - "Reset", "Clear" and "Clear filters" are used interchangeably.
  - Some section headings repeat the tab name.
  - Some badges carry no information, such as *Indexed* on every row when all documents are indexed.
- **L14. Rationale field:** it gives no guidance on what a good rationale looks like.

---

## 2. Role-by-role journey assessment

| | Business User | Supply-Chain Manager | Domain Expert | Compliance Reviewer | Administrator |
|---|---|---|---|---|---|
| **Primary goal** | Report a disruption and follow it to an outcome | Decide on pending cases with confidence | Advise on reviews; keep the knowledge base trustworthy | Verify that decisions were evidence-based and properly approved | Keep the platform ready; see operations at a glance |
| **First screen should show** | "Report a disruption" and *My cases*, each with a plain status and the next step | *Decisions waiting for you*, most urgent first, one clear action each | Consultations recorded with them; documents needing attention; cases in further review (read-only) | Recorded decisions and final reports, with a route to the audit trail | Platform readiness first, then operations counts; technical details on request |
| **Most important action** | **Report a disruption** | **Review and decide** (per case) | **Open a case under review** / **Check documents** | **Open decision record** / **Open audit trail** | **Open System Health** |
| **Unnecessary for this role** | Severity distribution, the full filter bar, knowledge health, token usage, validation internals | Distribution bars, duplicate lists | Submission controls, decision controls | Any action button; operational queue framing | Decision prompts |
| **After the action** | A progress view in plain steps, then the case page saying "Waiting for a Supply-Chain Manager to choose a plan" | A clear outcome ("Plan approved · final report ready", "Sent back for new plans"), plus **Next decision** | n/a (read-only) | n/a (read-only) | n/a |
| **Understandable unaided today?** | Partly: the overview is fine, the case page is not (H1, H2) | Mostly, but decoding validation values and switching tabs (H4) | Weakly: unclear purpose (M7) | Weakly: empty overview, no audit entry point (M7) | Yes for readiness; the overview is redundant |

**Domain Expert constraint (backend, not changed):** there is no consultation-*request* object. A manager records a consultation naming the expert, so the UI can show consultations already recorded with this expert, derived from case histories. It cannot show incoming requests or let experts reply in NEXUS. The page will say so plainly ("Your advice is recorded by the Supply-Chain Manager who consulted you").

---

## 3. Page-by-page proposal

**Global vocabulary (one shared module, used everywhere):**

| Backend value | Shown to users | Colour |
|---|---|---|
| `awaiting_approval` | Awaiting manager approval | amber |
| `manual_review` | Needs further review | amber (was red) |
| `in_progress` | Being analysed | blue |
| `completed` | Plan approved | green |
| `closed` | Closed without a plan | grey |
| `escalated` | Escalated outside NEXUS | grey |
| `failed` | Could not be processed | red |

Workflow stages:

| Backend node | Shown to users |
|---|---|
| Signal intake | Check the report |
| Supplier context | Gather supplier data |
| Policy retrieval | Find supporting documents |
| Scenario generation | Draft response plans |
| Constraint validation | Check plans against company rules |
| Risk comparison | Compare plans |
| Manager approval | Manager decision |
| Reporting | Final report |
| Manual review | Further review |
| Controlled error | Stopped safely |

Terms:
- *scenario* → **response plan** (*scenario* stays in technical details);
- *feasible* → **passes all checks**;
- *allowlist* → **approved supplier**;
- *citation / evidence* → **supporting document**;
- *rank/score* → **position in comparison** / **comparison rank**;
- *lead time* → **expected delivery time**; *required-by date* → **required delivery date**.

The backend values themselves are untouched.

**Technical details pattern.** One consistent collapsed "Technical details" disclosure holds the engineering information: tokens, attempts, budgets, step numbers, query IDs, scores, chunk IDs, index build, model. It is available to every role but closed by default. Nothing is deleted.

### Shell and identification
- **Account screen:** the button becomes **Continue as Supply-Chain Manager A** (it updates with the selection).
- The non-secure identification notice stays.
- The navigation is unchanged per role. *Approvals & Reviews* is relabelled **Decisions** for managers; that is the only role that sees it.

### Overview: one layout per role, with no duplicate table
- **A "Next step" card at the top.** One sentence and one primary button. For example:
  - managers: "1 plan awaits your approval and 4 cases need further review · **Review decisions**";
  - Business Users: "**Report a disruption**".
- **One focused list.**
  - Business User: *My cases*;
  - Manager: *Decisions waiting for you*;
  - Domain Expert: *Consultations recorded with you* and *Cases in further review*;
  - Compliance Reviewer: *Recorded decisions* and *Final reports*;
  - Admin: *Platform readiness* and *Open cases*.
  
  Each row shows: case · supplier · deadline · plain status · next step.
- **At most three or four summary tiles**, all clickable through to a filtered Cases list.
- **The full filterable table moves off the Overview.** It already exists as *Disruption Cases*; a "View all cases" link remains.
- **Distribution bars** stay for the Admin and Compliance views, where a portfolio picture is the job. Other roles drop them.

### Disruption Cases
- **Columns:**
  - Case (with type and a small severity badge);
  - Supplier;
  - Delivery deadline;
  - Status (plain label, with the next step underneath);
  - Last updated.
- **Item code and demand** move to the case page.
- **Filters:** search plus Status are always visible; the rest sit behind a **Filters** button on tablet and mobile.

### New Disruption
- **Grouped into three sections:**
  - What happened (type, supplier, item, severity, description);
  - What you need (quantity, deadline, signal date);
  - Budget (approved spend limit).
- **Plain labels and help text:**
  - "Units the affected supplier can still deliver";
  - Case ID with an example and a short format hint.
- **JSON upload** becomes a secondary link: "Upload a signal file instead".
- **Submit button** reads **Submit disruption report** and is protected against double submission.
- **While processing:** a progress panel with the plain stages ("Checking the report → Finding supporting documents → Drafting response plans → Checking against company rules…").
  - It shows the live stage if `GET /runs?case_id=` already shows the run while the workflow is still running; I'll verify this on the verification stack.
  - If the run isn't visible, it shows the stages as "usually takes under a minute" without claiming live progress. No fake progress either way.
- **Afterwards:** it lands on the case with "What happens next".

### Case workspace
- **A summary panel at the top, for every role.**
  - Status in plain words, plus **What happens next** and **Who acts**. For example: "A Supply-Chain Manager needs to choose one of 2 response plans that pass all checks."
  - Key facts: deadline, quantity, budget, supplier.
  - One action button, shown only to users allowed to take it.
  - For a case needing further review, the reason is in plain language, for example: "Only one response plan passed all company checks, and a manager must compare at least two. A manager will decide whether to draft new plans, close or escalate the case."
- **Tabs:**
  - renamed and reordered to **Summary · Response plans · Supporting documents · Progress · Decision · Final report**;
  - Decision appears only when a decision exists or is pending;
  - Final report appears only when available.
- **Summary (was Overview):** situation first. Supplier and logistics master data move into a collapsible "Supplier and logistics data" section, and the source filename moves to technical details.
- **Progress (was Workflow):** plain stage names, each with a one-line explanation. Attempts, tokens, steps and budgets go under technical details.
- **Supporting documents (was Evidence):** grouped by the question each answers ("Can alternate suppliers be used?"), each linking to its document passage. Query IDs, scores and ranks go under technical details.
- **Final report:** the provenance section moves into technical details; the other six sections stay.

### Manager decision (the most important change)
- **One screen to decide.** Each plan that passes all checks is a selectable card showing:
  - total cost against the budget;
  - delivery date against the deadline;
  - risk;
  - actions in one line;
  - "All 4 checks passed";
  - the number of supporting documents;
  - the position in comparison.
  
  "Compare side by side" opens the existing full matrix.
- **Failed checks in plain language**, with the backend's values preserved. For example:
  - "Delivers 18 Dec, 3 days after the 15 Dec deadline";
  - "Costs $52,000, $2,000 over the $50,000 budget";
  - "Covers 900 of the 1,000 units needed";
  - "Uses Dunmore Valve Works, which is not an approved supplier".
  
  Pass or fail stays the backend's; the sentence only rewords the stored values.
- **Plans that failed** are listed collapsed under "2 plans did not pass the checks · why", so nothing is hidden.
- **Action bar:**
  - primary **Approve selected plan**;
  - secondary **Request new plans**;
  - outline-red **Reject all plans** (filled red only inside its confirmation).
- **Rationale:** gets example guidance. A message under the disabled button says what is missing ("Select a plan and write a rationale of at least 10 characters").
- **After a decision:** a result panel ("Plan approved · the final report is ready", **Open final report**, **Next decision →**) as well as the toast.

### Further review (manager)
- **The reason** is explained in plain words.
- **Each allowed action** is a row with an explanation of what happens next, as now.
- **Button hierarchy:**
  - Draft new plans / Retry document search: primary;
  - Close case: secondary;
  - Escalate case: outline-red.
- The consultation form stays.

### Decisions (was Approvals & Reviews)
- **One list** ordered by urgency (approvals first, then by deadline), each row with a plain reason and **Review and decide**.

### Knowledge & Documents
- **Plain column names:** "Can be used as evidence?", "Approved by", "Review due".
- **The index-build panel** moves into technical details.
- **The per-row *Indexed* badge** only appears when a document is *not* indexed, removing noise.
- This also fixes the 1440 px overflow.

### Ask Documents
- Already close; minor changes only.
- **The status explanation** moves onto its own line.
- **Technical metadata** (index build, model, latency) goes into technical details.
- **The suggested questions** become shorter.

### Activity History
- **A default "Key events" view:**
  - submissions;
  - results ("2 response plans passed all checks");
  - decisions;
  - reviews;
  - final reports.
- **A "Show system steps" toggle** reveals the detailed node events and generation attempts.
- **Categories** shrink to five. Tokens move into technical details.

### System Health (Admin)
- Unchanged. It is already a plain summary plus collapsible technical details.

---

## 4. Button and interaction rules

**One rule set, applied to every page:**

| Element | Rule |
|---|---|
| Primary (filled navy) | **One per view**: the main next action ("Report a disruption", "Approve selected plan") |
| Secondary (outlined) | Supporting actions ("Request new plans", "Ask documents") |
| Text/subtle | Navigation, "View all cases", filter reset, technical-details toggles |
| Destructive | Outline red in normal views; filled red only in the confirmation dialog (Reject all plans, Escalate case, Close case) |
| Size | 36 px default, 30 px compact in tables, at least 40 px tap target on mobile |
| Loading | The label changes to the action in progress ("Approving…", "Submitting report…"); repeat clicks are blocked while pending |
| Disabled | Always paired with a visible reason |
| Success | A toast **and** an in-page result with the next step |
| Focus | A visible 2 px focus ring on every interactive element; keyboard reachable; icon-only buttons have accessible names |

**Label changes:**
- *Continue* → **Continue as {name}**
- *View details* (banner) → **Review and decide** for managers; removed for roles that cannot act (the summary panel already says what happens next)
- *Review queue* → **Review decisions (5)**
- *Submit disruption* → **Submit disruption report**
- *Approve selected scenario* → **Approve selected plan**
- *Reject* → **Reject all plans**
- *Request changes* → **Request new plans** (the backend decision remains `request_changes`)
- *Regenerate scenarios* → **Draft new plans**
- *Retry evidence retrieval* → **Search documents again**
- *Reset / Clear / Clear filters* → **Clear filters** everywhere

**Duplicate submissions:** every mutation (submit report, decision, review action, consultation, ask) is already disabled while pending. I'll recheck each one in the browser, and add a guard on the confirmation dialogs so a double-click cannot send twice.

---

## 5. Implementation sequence and likely files

Each step is small, verified in the real browser for the affected roles at desktop, tablet and mobile, and leaves the tests green. Tests that assert old labels are **updated**, not deleted.

| Step | Content | Main files |
|---|---|---|
| **R1. Foundations** | Shared vocabulary (statuses, stages, terms, reasons); button variant rules (outline-danger, loading labels, disabled reason); Badge tones; a "Technical details" disclosure component | `lib/status.ts`, `lib/vocabulary.ts` (new), `components/ui/Button.tsx`, `Badge.tsx`, `Disclosure.tsx` (new), `ui.module.css` |
| **R2. Case workspace** | Summary panel with next step; tab rename, order and visibility; Summary, Progress, Supporting documents and Report with technical details | `features/workspace/CaseWorkspacePage.tsx`, `OverviewTab.tsx`, `WorkflowTab.tsx`, `EvidenceTab.tsx`, `ReportTab.tsx`, `timeline.ts`, `labels.ts`, `workspace.module.css` |
| **R3. Manager decision** | Plan cards, plain check explanations, failed plans collapsed, action bar, disabled reasons, result panel; further-review hierarchy | `DecisionTab.tsx`, `ScenariosTab.tsx`, `explain.ts` (new) |
| **R4. Overview and Decisions** | Per-role Overview (next-step card, focused list, tiles); the Domain Expert consultations list derived from histories; Compliance decisions and reports lists; Approvals → Decisions | `features/overview/OverviewPage.tsx`, `roles.ts`, `derive.ts`, `useOverviewData.ts`, `features/approvals/*`, `app/navigation.ts` |
| **R5. New Disruption** | Grouped form, plain labels, secondary upload, progress panel (live only if verified) | `features/cases/NewDisruptionPage.tsx`, `cases.module.css` |
| **R6. Lists and knowledge pages** | Case list columns and filters; Knowledge columns and details; Ask details; Activity key events and system-step toggle | `CaseListPage.tsx`, `KnowledgePage.tsx`, `AskPage.tsx`, `ActivityPage.tsx`, `overview/derive.ts` |
| **R7. Shell, identify and final pass** | Account-screen label, nav label, mobile header and filter behaviour; full five-role journeys at 1440/768/375; screenshots; all suites; final report | `features/identity/IdentifyPage.tsx`, `components/layout/*`, `docs/ux_refinement_report.md` |

**Verification at the end:**
- frontend tests, `tsc -b`, the production build and `npm audit`;
- the backend offline suite;
- a recheck that `backend/` is unmodified and the presentation data still has its five official cases with DEMO-001 unapproved.

Any write-path check (submitting or deciding) uses the separate verification stack (port 8001 / 5174, scratch storage), never the presentation data.

---

## 6. Decisions needed before implementation

1. **"Response plan" instead of "scenario"** in customer-facing text. *Scenario* would stay in technical details and the report's provenance. *Recommended: yes.* The BRD's concept is unchanged; only the label is.
2. **"Needs further review" (amber) for `manual_review`**, instead of "Manual review" (red). *Recommended: yes.*
3. **Removing the full case table from the Overview** (it stays on Disruption Cases). *Recommended: yes.*
4. **Plain-language failed-check sentences** that state the gap ("3 days after the deadline", "$2,000 over budget"), using the backend's observed and limit values. This is display arithmetic only; pass or fail stays the backend's. *Recommended: yes.*
