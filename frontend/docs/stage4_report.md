# Frontend Stage 4 report: case management, workspace, scenarios, approval and manual review

This stage follows the approved frontend plan. It does not reopen the redesign (identity screen, Overview layout, role navigation, System Health). The BRD is the source of truth: the frontend never calculates feasibility, never selects or ranks scenarios, and never approves or overrides workflow state. Every figure, check, rank, validity status and route shown comes from the backend.

## 1. Delivered

| Area | What it does | Data source |
|---|---|---|
| **Disruption Cases** (`/cases`) | Case list with search (case, supplier, item, type), filters (status including "open", severity, affected supplier, period, "submitted by me"), sortable columns, pagination at 12 per page, and row click or keyboard to open | `GET /runs` (A4 case fields) |
| **New Disruption** (`/cases/new`) | Form mode or JSON-upload mode. Supplier and item selects come from master data. The form builds exactly the `DisruptionSignal` schema 1.0 (extra fields forbidden; `approved_spend_limit` is a decimal string, never a float) and uploads it as `<case_id>.json`, as the T10 contract requires. Client checks only help the user: Signal Intake validates again, and an `invalid_input` answer is shown as-is with a link to the failed run. The page shows a running state, then opens the new case. | `GET /reference` (A3), `POST /cases` |
| **Case workspace** (`/cases/:runId`) | Header with case, supplier, item, required-by date, submitter, severity and status; a pending-action banner; and six tabs. The workspace opens on the Decision tab when an action is pending and the user may decide; `?tab=` is deep-linkable. | `GET /runs/{id}`, `/history`, `/report` |
| Overview tab | Signal as validated, data-quality flags, inventory context, supplier table and logistics table from the Supplier Context node | `RunDetail.case`, `data_flags`, `supplier_context` (A5) |
| Workflow tab | The eight BRD stages in order, plus Manual Review and Controlled Error **only when they ran**. States (completed, active, awaiting approval, paused for review, routed to manual review, failed, pending, not reached) are derived only from recorded node events; nothing later is predicted. Each stage expands to show its events. Generation attempts (budget, trigger, outcome, token usage, rate-limit wait), decisions and review cases are listed alongside. | `GET /runs/{id}/history` |
| Evidence tab | The per-query evidence assessment and retrieved passages with scores; each citation opens the evidence viewer | `RunDetail.evidence` |
| **Evidence viewer** (drawer, opened from any citation) | The **actual passage text**, document name, version, type, section heading, page, validity evaluated at the case's signal date, approval status and approver, whether the chunk is in the active index, approved claim tags with their scope, and citation metadata (retrieval score, query, chunk id). It never fabricates: a load error is shown as an error. | `GET /knowledge/chunks/{id}?as_of=` (A6) |
| **Scenarios tab** (comparison explorer) | Side-by-side matrix with scenario pickers and a "feasible only" filter. Rows: total cost, purchase and logistics cost, latest delivery and lead time, risk score, actions (on-hand use plus supplier, quantity and route), the **four deterministic checks** (stock, lead time, spend limit, supplier allowlist) with observed value, limit and violations, evidence support with failed claims, citations, assumptions and trade-offs (unevidenced items are labelled "Not Evidenced: model assumption"), comparison rationale, and the model narrative (labelled display-only). Feasibility and rank badges are the backend's; the rank is labelled advisory. | `RunDetail.scenarios`, `comparison` |
| **Decision tab: manager approval** | Radio list of **only the backend's feasible scenario ids**, with the advisory rank; a rationale of at least 10 characters is required. Reject, Request changes and Approve each open a confirmation dialog that restates the effect and the rationale. Nothing is sent before confirmation. Backend errors are shown as-is. The approver, timestamp and rationale appear in "Recorded decisions". | `POST /runs/{id}/decision` |
| **Decision tab: manual review** | The reason (human label plus the recorded detail, for example "1 feasible scenario(s) in the last attempt (1 distinct)"), **only the actions in `allowed_actions`** (regeneration is never offered for evidence problems, because the backend does not offer it), a required rationale with confirmation, and the Domain Expert consultation form (expert chosen from the identity directory, notes recorded with the case). | `POST /runs/{id}/manual-review`, `.../consultations` |
| Read-only view | Users who are not managers see what is pending, and that only a Supply-Chain Manager can act; no controls are shown | — |
| **Report tab** | Requested **only when the backend reports `report_available`** (after approval). It shows the selected plan, decision, approver and rationale, the planned actions with their citations, and the validation results. Before approval it shows "No report yet" and makes no request. | `GET /runs/{id}/report` |
| **Approvals & Reviews** (`/approvals`, managers) | Two queues, "Awaiting approval" (with the feasible count) and "Manual review" (with the reason), each linking to the case's Decision tab | `GET /runs?status=…`, `GET /runs/{id}` |

New shared UI: `Drawer`, `Tabs` (arrow-key navigation, and the active tab is kept in view when the bar scrolls on narrow screens), `TextAreaField`. Formatting is for display only: `formatRisk` shows the backend's weighted risk score exactly as stored (see §8), and spend-check values reported in integer cents are shown as dollars.

## 2. Backend additions (strictly additive and read-only; documented first in `backend/docs/frontend_api_additions.md`)

| Id | Endpoint / field | Why it is needed | Regression protection |
|---|---|---|---|
| A3 | `GET /reference` (all roles) | The intake form must offer valid supplier and item ids; the workspace shows supplier and logistics master data | New router only; route inventory and 401 matrix updated; per-role test |
| A5 | `RunDetail.supplier_context` (optional, null before that node ran) | The Overview tab shows the Supplier Context node's stored output instead of recomputing it | Optional field with a default; existing clients unaffected; equality-with-state test and a null test for intake rejection |
| A6 | `GET /knowledge/chunks/{chunk_id}?as_of=` | The evidence viewer must show the real passage text, version, section, page and validity | Read-only lookup; 404 for unknown ids; validity uses the existing `document_validity` (stale case tested at 2027-04-05) |

No T0–T9 behaviour changed. There is still no `/activity` endpoint.

## 3. Changed files

**Backend:** `routers/reference_routes.py` (new), `routers/knowledge_routes.py`, `routers/views.py`, `models/api_models.py`, `main.py`, `docs/frontend_api_additions.md`, `tests/api/test_api_stage4_additions.py` (new, 9 tests), `tests/api/test_api_identity.py` (route inventory and 401 matrix).

**Frontend:**
- **API:** `api/types.ts`, `api/endpoints.ts` (`knowledgeApi.chunk`, `referenceApi.get`).
- **UI:** `components/ui/Drawer.tsx`, `Tabs.tsx`, `overlay.module.css` (new); `Field.tsx` (`TextAreaField`); `index.ts`.
- **Cases:** `features/cases/CaseListPage.tsx`, `NewDisruptionPage.tsx`, `cases.module.css`; `CaseSummaryPage.tsx` was removed and replaced by the workspace.
- **Workspace:** `features/workspace/*` (page, six tabs, `timeline.ts`, `labels.ts`, `useCase.ts`, CSS).
- **Evidence:** `features/evidence/*` (provider and drawer, citation chip, validity labels).
- **Approvals:** `features/approvals/*`.
- **Other:** `app/App.tsx` (routes, `EvidenceProvider`) and `lib/format.ts` (`formatRisk`).
- **Tests:**
  - new: `features/workspace/timeline.test.ts`, `CaseWorkspacePage.test.tsx`; `features/cases/NewDisruptionPage.test.tsx`, `CaseListPage.test.tsx`;
  - updated: `test/mockBackend.ts` (the full RunDetail shape via `runDetail()`).
- **Docs:** `docs/stage4_report.md`, `docs/screenshots/stage4/*`.

## 4. Tests

| Suite | Result |
|---|---|
| Backend offline (`pytest`) | **872 passed**, 45 deselected |
| Backend integration (`pytest -m integration`) | **37 passed** |
| Stage 4 and identity API tests | 76 passed |
| Frontend (`vitest`) | **71 passed** in 9 files; this stage adds 23 |
| `tsc -b` / `npm run build` / `npm audit --omit=dev` | clean / built (383 kB JS, 115 kB gzip) / 0 vulnerabilities |

The new frontend tests cover:
- **Timeline derivation:**
  - the eight stages are always listed in order;
  - awaiting approval, with reporting not predicted;
  - routing to manual review, with control nodes shown only when they ran;
  - failures and controlled errors;
  - nodes that ran more than once.
- **Intake:**
  - `validate` field errors;
  - `buildSignal` produces the exact schema with a decimal-string spend limit and an optional description;
  - end to end: the uploaded file is named `CASE-UI-001.json`, its JSON body is correct, and the app opens the new case.
- **Manager approval:**
  - only feasible ids are offered;
  - approve stays disabled until a scenario and a 10-character rationale are given;
  - nothing is sent before confirmation;
  - the exact POST body and `X-User-Id` are sent;
  - reject sends no scenario id;
  - non-managers get a read-only view.
- **Manual review:**
  - the reason and only the allowed actions are shown (no regenerate);
  - consultation is present;
  - the exact POST body is sent.
- **Evidence:** the drawer shows the backend passage text and section, and asks for validity at the case's signal date.
- **Report:** it is neither requested nor shown before approval.
- **Scenario matrix:** feasible and infeasible scenarios, check violations, dollars, unevidenced assumptions.
- **Case list:** pagination, search, status and severity filters, row navigation, and the New disruption action only for submitters.
- **Approvals:** both queues with feasible counts, review reasons and links; manager-only access.

## 5. Browser verification (real backend and live Groq, in-app browser)

The write path was exercised on a **separate case, CASE-UI-001**, never on the presentation data:

1. As a Business User, CASE-UI-001 was submitted through the New Disruption form. The running state was shown, and the workflow reached *Awaiting approval* (attempt 2, after one automatic regeneration).
2. As the Supply-Chain Manager, the Decision tab opened by default with 3 feasible, ranked options. The Rank 1 option was approved with a rationale through the confirmation dialog. The status became *Completed*, and "Recorded decisions" showed the approver, timestamp and rationale.
3. The Report tab showed the selected plan ($45,000; delivery 10 Dec 2026), the decision, the actions with citations, and the checks.
4. A report citation (CTR-AURORA-2026 v2 §3) opened the evidence drawer: the real contract passage, page 3, "Usable evidence", approved, in the active index, the approved tag with its supplier scope, and the citation metadata.
5. The Workflow tab showed all eight stages completed, Scenario Generation and Constraint Validation with 2 runs each, and both generation attempts with token usage and the rate-limit wait.
6. The DEMO-005 manual-review panel was **viewed only** (nothing submitted). It showed the reason "Fewer than two feasible scenarios" (1 distinct), and only Regenerate, Close and Escalate (no retry retrieval), plus the consultation form.

Afterwards the presentation dataset was restored with the documented procedure: reset, seed-db, ingest, restart, `load-official` at 90 s pacing. See §7.

**Responsive layouts:**
- **Mobile (375 px):** header, banner, decision options and the scenario matrix all work.
- **Tablet (768 px):** Approvals reflows to one column.
- **Fixed during this check:**
  - the active tab was off-screen in the scrolling tab bar; it now scrolls into view;
  - scenario-picker labels overflowed their fixed-height pills;
  - the matrix row header took half the phone width; it is now narrower below 640 px.

**Screenshots** (`docs/screenshots/stage4/`): `01-new-disruption-form`, `02-new-disruption-running`, `03-manager-decision`, `04-approve-confirmation`, `05-decision-recorded`, `06-final-report`, `07-evidence-drawer`, `08-workflow-timeline`, `09-manual-review-demo005`, `10-mobile-scenario-matrix`, `11-tablet-approvals`, `12-case-list-restored`, `13-demo001-scenarios-restored`.

## 6. Outstanding issues and limitations

- The tablet and mobile shell issues reported at first were fixed in the follow-up correction (§8).
- The case list loads up to 200 runs and filters on the client. That is fine for this dataset, but a large deployment would need server-side filtering (backend scope).
- Evidence validity in the drawer is evaluated at the case's signal date, so a citation can read "usable" there while the same document is stale today. This is intentional and matches the backend's validation; the drawer states the evaluation date.
- The Q&A (Ask Documents), Knowledge & Documents, and Activity History pages remain honest placeholders until Stage 5.

## 7. Presentation dataset

The dataset was restored after the browser checks, using `presentation_data.py reset --yes`, `cli.py seed-db`, `cli.py ingest`, a backend restart, then `presentation_data.py load-official` (90 s pacing, live Groq). CASE-UI-001 is gone. The database state, verified through the API, is:

| Case | Status | Detail |
|---|---|---|
| DEMO-001 | **awaiting_approval** | **2 distinct feasible plans** (validation event `{"distinct_feasible": 2, "feasible": 2, "scenarios": 2}`), **0 manager decisions**, no selected scenario, `report_available` false, and the report endpoint returns 404. **It remains unapproved for the presentation.** |
| DEMO-002 to DEMO-005 | manual_review | `insufficient_feasible_scenarios` after the automatic regeneration, as `expected_outcomes.json` expects |

DEMO-006 and DEMO-007 were not submitted. Live output varies between loads: this load produced two distinct feasible plans for DEMO-001, where the previous one produced three. Both satisfy the route, which needs at least two.

## 8. Corrections after review

**Responsive application shell** (`components/layout/Header.tsx`, `layout.module.css`)
- **Collapsed rail (≤ 1100 px, or collapsed by the user):** only the logo mark is shown. The "NEXUS / Supply Chain Intelligence" text is hidden, so it no longer overflows. The opened mobile drawer shows the full wordmark again.
- **User identity:**
  - On desktop, the name and role stay on one line each, ellipsised at 200 px.
  - At ≤ 1100 px only the avatar and chevron show; the full name and role are in the tooltip and the menu.
- **Attention badge:** it never wraps (`white-space: nowrap`, `flex: none`). On phones it shows the bell and the count only; the accessible label still reads "N cases need your attention".
- **Header context:** the product name and divider are hidden at ≤ 900 px. The page title truncates with an ellipsis on phones.
- **Approvals rows** (Stage 4 page) wrap on phones instead of squeezing the case text into a narrow column.
- **Checked layouts:**
  - desktop 1440 px;
  - tablet 768 px: rail, header, Approvals, case list, case workspace;
  - mobile 375 px: header, navigation drawer, Approvals, case workspace, scenario matrix, manual review.
  
  The page has no horizontal overflow (`scrollWidth` equals the viewport width).

**Risk score: verified against the backend.** The two values in the earlier report belong to **different scenarios**, so there was no calculation discrepancy:
- `1.6667` was the third scenario of the test case CASE-UI-001, which was deleted by the dataset reset.
- `1.63` was DEMO-001's Rank 1 scenario after the reload. Its raw API value is `risk_score = 1.625`; the Rank 2 scenario's is `1.6875`.

The check did find a display problem: the backend rounds the score to 4 decimals (`scenario_calculator.py`, `round(weighted / total_qty, 4)`) and quotes that value in the comparison rationale ("risk 1.625"). The UI's 2-decimal rounding therefore made the Risk row (1.63) disagree with the rationale on the same screen. `formatRisk` now shows the stored value unchanged, dropping only trailing zeros: 1.625, 1.6875, 1.6667, 1.5. The backend calculation is untouched. A unit test (`lib/format.test.ts`) pins this behaviour with the observed values.

**Retaken screenshots:**
- `03-manager-decision` (now the DEMO-001 decision panel, view only, risk 1.625 / 1.6875);
- `10-mobile-scenario-matrix`, `11-tablet-approvals`, `13-demo001-scenarios-restored` (1.625 / 1.6875).

**New screenshots:** `14-mobile-manual-review`, `15-mobile-header-approvals`, `16-mobile-navigation-drawer`, `17-tablet-case-list`, `18-mobile-case-header`.

Screenshots 01–02 and 04–08 (CASE-UI-001, desktop) are unaffected: the desktop shell looks the same, and the report's risk value 1.5 displays identically under both rules.
