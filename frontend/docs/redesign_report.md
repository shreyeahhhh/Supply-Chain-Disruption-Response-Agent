# Frontend UX redesign report

Status: implemented and verified against the real backend, awaiting review. No unrelated features were started.

## 1. "Demo" removed from the interface

These are presentation-only changes; backend ids and database records are unchanged.
- **Names:** seeded names such as "Demo Supply-Chain Manager A (synthetic)" are displayed as "Supply-Chain Manager A" (`lib/format.ts` `personName`).
- **Header:** the badge now reads **"Synthetic data"**, the user menu says "Signed in as" and offers **"Switch account"**, and the note reads "Account selection identifies you to the backend; it is not authentication."
- **Account screen:** the heading is "Choose an account". The backend's notice (which contains "Demonstration") is replaced by the frontend wording "Identification only, not authentication…".
- **Synthetic-data disclosure kept:**
  - brand panel: "Synthetic environment · all cases, suppliers and documents are synthetic";
  - a "Synthetic environment" tag on mobile;
  - the header badge;
  - the sidebar footer ("Synthetic environment · identification only, not authentication").
- **Tests:** two tests assert that the rendered page contains no "Demo".

## 2. Account selection redesign

- **Layout:** balanced split, with a concise brand panel (headline, five-step flow, one sentence).
- **Account list:** a compact single-column list of the five roles with role icon, role name, person name and id, and a clear selected state (teal border, filled icon, check).
- **Action bar:** fixed at the bottom with **Continue** and either the selected role's summary or "Enter a user ID instead". The list scrolls inside its own area, so Continue never moves off screen.
- **Verified:** with no scrolling at 1366×768 and 1440×900; on mobile (375×812) all five roles and Continue fit.
- **Warning:** compact one-line notice; never removed.

## 3. Landing and role routing

- **Landing:** after Continue every user lands on **Overview**. The old "return to the page you came from" behaviour caused an Administrator to land on Approvals and was removed.
- **Direct links:** a page the role cannot use, opened directly, redirects to Overview with a toast ("Approvals & Reviews is not available…"). There is no permission-denied page.
- **Sidebar:** shows only permitted links (registry plus capabilities mirroring the backend). Approvals & Reviews appears for managers only; System Health for administrators only. Tested for all five roles.
- **Backend:** permissions unchanged; every request is still authorised by the backend.

## 4. Overview (role-aware, real data only)

**Data sources:**
- `GET /runs` (with A4 case fields);
- `GET /runs/{id}` for runs needing action;
- `GET /runs/{id}/history` for the 20 most recent runs (activity feed, built from run histories with no `/activity` endpoint, as you required);
- `GET /knowledge/sources`;
- `GET /ready` (administrators).

**Sections:**
- **Header:** date, "Welcome, <name>", the role, and a one-line, role-specific status computed from real counts.
- **KPI tiles (4 per role):** clickable to filter the queue (selected state shown).
  - Manager: awaiting approval, manual review, in progress, completed.
  - Business User: my submissions, in the workflow, reports ready, rejected at intake.
  - Domain Expert: manual review, evidence issues, usable documents, documents not usable.
  - Compliance Reviewer: final reports, recorded decisions, closed, escalated.
  - Administrator: cases recorded, open, failed, platform readiness (opens System Health).
- **Disruption case queue:**
  - order: cases needing a decision first, then severity, then most recent activity;
  - filters: search, status (including "Open"), severity, supplier, submission period, and "My submissions" for business users;
  - sortable columns, pagination, keyboard-accessible rows that open the case.
- **Action centre:** role-specific (decisions required, your cases, needs inspection, ready for audit, needs attention), with real review reasons and feasible-scenario counts.
- **Case distribution:** status and severity bars from real counts, each clickable to filter.
- **Recent workflow activity:** submissions, scenario generation (with attempt), validation ("2 of 3 scenarios feasible"), comparisons, pauses, manual-review routing, decisions with actor and rationale, consultations, intake rejections and reports.
- **Right column:** Knowledge base health (approved, usable and indexed counts, active index, each document's validity), or System health for administrators.
- **Quick actions:** permission-aware (New disruption, Review queue, Ask documents, System Health).
- **Sparse and empty data:** meaningful empty states ("No disruption cases yet", "No workflow activity yet", "Distributions appear once cases exist"). KPIs show real zeros. No chart, KPI or trend is invented.

**Case summary (`/cases/:runId`, interim).** Queue rows and feed items open a real case summary from `GET /runs/{id}`: details, current stage, pending action and reason, and rejection message. It states that the full workspace arrives in Stage 4.

## 5. System Health

- **Navigation:** renamed from "System"; administrator-only and not a landing page.
- **Overview:** a readiness banner plus five service tiles (database, workflow checkpoints, LLM provider, embedding model, vector index), each with a status and a plain-language summary.
- **Technical details:** a collapsible section, closed by default, with component internals and the non-secret configuration grouped into language model, retrieval and embeddings, workflow limits and platform. Data is from `GET /ready`; the API key is never returned.

## 6. Visual system

- **Kept:** palette and type unchanged.
- **Added:** a reusable `DataTable` (sorting, pagination, accessible rows, single-line cells), KPI tiles, bar lists, an activity timeline, and refined hover, selected and focus states.
- **Restrained:** borders rather than shadows, short transitions, no gradients, glass effects or decorative AI graphics.
- **Responsive:** 4 → 2 → 1 KPI columns, the side column stacks below 1100 px, and the sidebar becomes an icon rail and then a drawer.

## 7. Backend change (additive, documented first: `backend/docs/frontend_api_additions.md` A4)

- **Contract:** `GET /runs` (and therefore `GET /runs/{id}`) gains optional case fields copied from the stored disruption and master data, plus `offset` (0–800) for pagination. Nothing is computed. A run rejected at intake has `null` case fields.
- **Files:**
  - `models/api_models.py`: `RunSummary` optional fields;
  - `routers/views.py`: `run_summary` reads the stored disruption;
  - `routers/workflow_routes.py`: `offset`.
- **Tests:** `tests/api/test_api_run_case_fields.py` (3).

## 8. Changed files

**Backend:**
- `docs/frontend_api_additions.md`
- `models/api_models.py`
- `routers/views.py`
- `routers/workflow_routes.py`
- `tests/api/test_api_run_case_fields.py` (new)

**Frontend, modified:**
- `api/types.ts`, `api/endpoints.ts`
- `app/App.tsx`, `app/navigation.ts`
- `auth/guards.tsx`
- `components/layout/Header.tsx`, `Sidebar.tsx`, `layout.module.css`
- `components/ui/index.ts`
- `features/identity/IdentifyPage.tsx`, `identify.module.css`
- `features/system/SystemPage.tsx`, `system.module.css`
- `lib/format.ts`
- `test/mockBackend.ts`
- `app/App.test.tsx`

**Frontend, new:**
- `lib/status.ts`
- `components/ui/DataTable.tsx`, `table.module.css`
- `features/overview/` (`OverviewPage`, `OverviewRoute`, `useOverviewData`, `roles`, `derive`, `overview.module.css`, tests)
- `features/cases/CaseSummaryPage.tsx`, `cases.module.css`
- `docs/redesign_report.md`, `docs/screenshots/redesign/*`

## 9. Tests and verification

| Check | Result |
|---|---|
| Frontend `npm test` | **48 passed**: account selection 4, role routing 8, system health 2, header 1, Overview 8, derivation 7, API client 6, permissions 12 |
| Frontend `npm run build` (tsc and Vite) | passes |
| Backend offline `pytest -q` | **831 passed** |
| Backend integration `pytest -q -m integration` | **37 passed** |

**Browser verification** (real backend with real runs created through the API with live Groq: DEMO-001 to DEMO-005, a second DEMO-001, and DEMO-007):
- all five role Overviews;
- direct `/approvals` as administrator (redirect and toast);
- System Health with expanded technical details;
- the account screen at 1366×768, 1440×900 and 375×812;
- no request loop (0 requests in 20 s idle; 22 on load).

**Screenshots** (`docs/screenshots/redesign/`):
1. account selection (desktop, with a selected account);
2. account selection (mobile);
3. manager Overview;
4. manager Overview (activity and knowledge);
5. Business User Overview;
6. Administrator Overview;
7. Administrator redirected from `/approvals`;
8. System Health;
9. System Health technical details.

## 10. Findings and limitations

1. **Backend finding: near-duplicate "distinct" scenarios.** In the live DEMO-005 run, Groq returned "Brighton 600 by air" and "Brighton 300 + 300 by air". Both are genuinely feasible, but they are the same plan (same cost and legs). The T7 distinctness check compares action lists literally, so they counted as two feasible scenarios and the case reached approval, whereas the dataset expects manual review. I recommend normalising proposals (aggregating quantity per supplier and option) before the distinctness check. This was not changed here because it is backend logic outside this UI stage.
2. **Live rate limiting is visible in the data.** DEMO-003 and DEMO-004 show "LLM rate limited". The seeding runs hit the 8,000-token-per-minute allowance, and the backend correctly took its controlled `rate_limited` manual-review path.
3. **Activity covers the 20 most recent runs** (stated in the compliance KPI caption when more exist). This is sufficient for the official 3–5 case dataset; a dedicated endpoint can be reconsidered if needed.
4. **The case summary page is interim.** The full workspace (timeline, evidence, scenario comparison, decisions) is Stage 4. "All cases", Knowledge, Ask and Activity pages are still placeholders for their planned stages.
5. **Screenshots are scaled** by the preview pane, at about 675 px wide.
6. **Nothing has been committed.**
