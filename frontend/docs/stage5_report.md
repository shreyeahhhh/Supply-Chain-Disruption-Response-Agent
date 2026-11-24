# Frontend Stage 5 report: knowledge, document Q&A, activity history and final reports

This stage follows the approved plan: Knowledge & Documents, Ask Documents, Activity History, and the final report. The design system and completed pages are unchanged; the only edits to earlier work are the fixes listed in §5. No backend change was needed: every screen uses existing endpoints.

## 1. Delivered

| Page | What it shows | Backend source |
|---|---|---|
| **Knowledge & Documents** (`/knowledge`, all roles) | Summary (registered, usable as evidence, approved but not usable, in the active index); a documents table (name and identifier, type, version, approval with approver, effective / review-due / expiry dates, index status, evidence validity with an explanation); the active index build (id, embedding model, dimensions, chunking, built at); a "Needs attention" list of approved documents that cannot be cited; and a legend of validity states. Search, type and validity filters. A **"Validity as of" date** asks the backend to evaluate validity on another day, so the presenter can show how documents become stale (for example SOP-DISR-001 on 2027-04-05). It is **read-only**: no upload, approve or delete is offered, because the API supports inspection only. | `GET /knowledge/sources?as_of=` |
| **Ask Documents** (`/ask`, all roles) | A knowledge-search workspace: question box (3–500 characters, Ctrl+Enter), optional "documents valid on" date, and suggested questions mapped to sections the knowledge pack actually covers, plus one deliberately outside it. The answer shows an **Evidenced / Insufficient evidence / Not evidenced** status with a plain explanation and the backend's reason. Each statement carries its citation chips. A numbered **Sources** list gives document, version, type, section, page and retrieval score; any source or chip opens the evidence drawer with the actual passage, evaluated on the answer's date. **Relevant but not usable** lists the documents the backend excluded, with their validity. Provenance shows the validity date, index build, model and latency, or "no language model call was needed". Loading, rate-limit (with the backend's Retry-After), 502 (no validated answer) and 503 states are handled. Recent questions are kept for this browser session only. | `POST /knowledge/ask`, `GET /knowledge/chunks/{id}` |
| **Activity History** (`/activity`, all roles) | An audit-style timeline grouped by day:<br>• case submissions;<br>• every completed workflow node;<br>• generation attempts (trigger, outcome, token usage);<br>• validation results (feasible / distinct counts);<br>• routing to manual review;<br>• manual reviews opened (reason);<br>• manager decisions and review actions (with rationale);<br>• Domain Expert consultations;<br>• recorded errors.<br>Each event shows its time (absolute and relative), the case link, and the responsible user's name, role and ID. Filters: event-type chips with counts, case, responsible user, period and text search; "show more" paging. A footnote states that events come from the recorded history of the 40 most recently updated cases. There is no `/activity` endpoint: events are only what the backend recorded. | `GET /runs`, `GET /runs/{id}/history` |
| **Final report** (case workspace → Report) | Rebuilt as a formatted document:<br>• cover (case, issue time, run id, "Approved plan", **Print or save as PDF**);<br>• 1 Case details;<br>• 2 Approved plan (figures, actions with citations, assumptions and trade-offs with citations, model-written risk narrative labelled display-only);<br>• 3 Supporting evidence (each cited passage once, with what it supports; opens the passage);<br>• 4 Validation results (the 4 checks and evidence support per material claim);<br>• 5 Manager decision (decision, approver, time, record #, rationale);<br>• 6 Feasible alternatives considered (backend ranking and rationale, approved plan highlighted);<br>• 7 Provenance (retrieval round, evidence per query, index build, embedding model, generation attempts, language model).<br>The report is still requested **only when the backend reports `report_available`**. Print hides the navigation, header, tabs and banners. | `GET /runs/{id}/report` |

The frontend still never retrieves, ranks, filters evidence, computes validity, or decides an answer's status. Every value shown comes from the backend.

## 2. Backend

There were **no backend changes** in Stage 5 (`git status backend/` is clean). The existing endpoints already provide everything: `/knowledge/sources` (with `as_of`), `/knowledge/ask`, `/knowledge/chunks/{id}` (A6, Stage 4), `/runs/{id}/history` and `/runs/{id}/report`.

## 3. Changed files

**New:**
- `features/knowledge/` (KnowledgePage, CSS, test);
- `features/ask/` (AskPage, CSS, test);
- `features/activity/` (ActivityPage, CSS, test);
- `features/workspace/ReportTab.test.tsx`, `auth/IdentityProvider.test.tsx`;
- `test/fixtures/report_case_verify.json`: a real report produced by the backend for a synthetic verification case in separate storage. It contains no secrets, and its synthetic values are taken from the knowledge pack and master data.

**Changed:**
- `features/workspace/ReportTab.tsx` (the report document) and `workspace.module.css` (report and print styles);
- `features/overview/derive.ts`:
  - activity categories and the opt-in `detailed` mode;
  - the Overview's compact feed is unchanged, and a test pins this;
- `features/evidence/validity.ts` (`DOC_TYPE_LABELS`) and `EvidenceProvider.tsx` (document type label);
- `app/App.tsx` (the three routes);
- `components/ui/Tabs.tsx` (scroll margin);
- `components/layout/Sidebar.tsx` and `Header.tsx` (`nx-no-print`), `layout.module.css` and `styles/base.css` (print rules);
- `features/workspace/CaseWorkspacePage.tsx` (`nx-no-print` on the back link, banners and tabs);
- `auth/IdentityProvider.tsx` (restore fix, §5).

**Docs:** `docs/stage5_report.md`, `docs/screenshots/stage5/*`.

## 4. Tests

| Suite | Result |
|---|---|
| Frontend (`vitest`) | **95 passed** in 15 files; Stage 5 adds 22 |
| `tsc -b` / `npm run build` / `npm audit --omit=dev` | clean / built (423 kB JS, 126 kB gzip) / 0 vulnerabilities |
| Backend offline (`pytest`) | **872 passed**, 45 deselected (unchanged; no backend change) |

New coverage:
- **Knowledge:**
  - documents, versions, validity and index status as returned;
  - summary counts;
  - read-only (no upload, approve or delete);
  - the "as of" date is sent to the backend (`?as_of=2027-04-05`), not computed;
  - filters;
  - error state.
- **Ask:**
  - the exact POST body;
  - an evidenced answer with sources;
  - a source opens the passage evaluated on the answer's date;
  - Not Evidenced with the reason and no sources;
  - Insufficient Evidence with excluded documents;
  - a 429 shows the Retry-After seconds;
  - session history.
- **Activity:**
  - the compact Overview feed is unchanged;
  - detailed events (nodes, attempts with token usage, review opened, consultation, errors);
  - filters by category, case, user and text;
  - day grouping;
  - the page shows time, case link, user name and role, and rationale, and calls only `/runs/{id}/history` (never `/activity`).
- **Report:**
  - all seven sections from the real report fixture;
  - the stored risk score 1.625;
  - the approver;
  - the model;
  - the spend limit from cents;
  - unique supporting evidence and what each passage supports.
- **Identity restore:**
  - a transient failure keeps the selection and retries;
  - a 401 drops it;
  - repeated 5xx keeps the stored selection.

## 5. Fixes to earlier work found during Stage 5

- **Identity lost after navigation (Stage 2 bug, fixed).** The identity was occasionally lost after navigating or reloading. The cause was that restoring the stored identity treated *any* `GET /me` failure as "invalid identity" and cleared it. That includes a request aborted by a page navigation, which the browser network log confirmed. Now only a backend **401** drops the selection. Transient failures retry with backoff (0.5, 1, 2 s), and after repeated failures the app asks to select again **without erasing** the stored selection. After the fix, the identity survived reloads and viewport changes in the browser.
- **Evidence drawer document type** read "Sop". It now uses shared labels ("Standard operating procedure").
- **Tabs:** the active tab keeps a 16 px margin when the bar scrolls, so it is never clipped on phones.

## 6. Browser verification

**Presentation stack** (port 8000/5173, **view-only plus read-only Q&A**; nothing was submitted or decided):
- **Knowledge** shows 3 documents, all usable and indexed, plus the active build `IB-a0858148170490f3`. As of 2027-04-05, SOP-DISR-001 becomes "Stale: review overdue" (2 usable, 1 needs attention), as computed by the backend.
- **Ask, "When is expedited air freight allowed…":** Evidenced, citing SOP-DISR-001 v1 §5 (page 5, score 0.653), answered in 1.7 s. The source opened the actual §5 passage.
- **Ask, "warranty period for the V200 control valve":** Not evidenced, with the backend's reason.
- **Activity** shows 57 events across the 5 official cases, with token usage per generation attempt and the correct trigger labels.

**Report verification without touching the demo data.** A separate backend was run on port 8001 with scratch storage (`SUPPLY_CHAIN_STORAGE_DIR`), plus a second frontend on port 5174 proxied to it (`NEXUS_BACKEND_URL`):
1. CASE-VERIFY-001 (DEMO-001's signal under a new case id) reached awaiting approval with 3 feasible plans.
2. It was approved in the UI.
3. The Report rendered all seven sections from the stored payload. The risk score 1.625 matches the backend rationale text ("risk 1.625"), confirming the Stage 4 display correction.
4. Activity on that instance shows the approval with its rationale and the approver's name, role and ID.

Both verification servers were stopped afterwards. The presentation data was rechecked: **5 official runs; DEMO-001 awaiting approval, 0 decisions, report 404.**

**Responsive layouts:**
- Knowledge, Ask, Activity and the Report were checked at 1440 px and 375 px, and the shell at 768 px.
- On phones, the Knowledge stats stay 2 per row and the Activity type chips become one scrollable row.

**Screenshots** (`docs/screenshots/stage5/`):
- `01-knowledge-documents`, `02-knowledge-validity-as-of-2027-04-05`;
- `03-ask-evidenced`, `03b-ask-citation-passage`, `04-ask-not-evidenced`;
- `05-report-cover-case`, `06-report-plan-actions`, `07-report-evidence-validation`, `08-report-decision-alternatives`;
- `09-activity-history`, `10-activity-with-decision`;
- `11-mobile-activity`, `12-mobile-knowledge`, `13-mobile-ask`, `14-mobile-report`.

`03-ask-evidenced` and `04-ask-not-evidenced` were taken before the drawer label fix, which they do not show.

## 7. Outstanding issues and limitations

- At exactly 1440 px, the Knowledge table scrolls by a few pixels when a document shows the wider "Stale: review overdue" badge. The content stays reachable.
- Activity History loads histories for the 40 most recently updated cases, one request per case. That is fine for the demo; a large deployment would want a paged history API (backend scope).
- Print styles were checked in the code but not captured as a PDF here: the in-app browser cannot render print preview.
- Ask history lives in the browser tab's sessionStorage and disappears when the tab closes, by design (nothing is stored on the backend).
