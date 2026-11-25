# Verification record (25 Nov 2026)

## 1 · Walkthrough environment prepared through the real workflow

`walkthrough_data.py prepare` on the walkthrough backend (port 8002, `storage_walkthrough`). Each case was submitted through `POST /cases`; follow-ups used only the permitted manager endpoints.

| Case | Submitted → | Follow-up (API) | Final state | Plans (eligible / failing checks) | Evidence passages | Decisions | Consultations | Report | Time |
|---|---|---|---|---|---|---|---|---|---|
| WALK-101 | awaiting approval | approve (comparison rank 1), with a reason | completed | 2 (2 / 0) | 18 | 1 | 0 | yes | 45 s |
| WALK-102 | further review | consultation with U-EXP-01 | manual_review | 2 (0 / 2) | 18 | 0 | 1 | no | 44 s |
| WALK-103 | further review | close, with a reason | closed | 2 (0 / 2) | 18 | 1 | 0 | no | 53 s |
| WALK-104 | awaiting approval | none | awaiting_approval | 2 (2 / 0) | 18 | 0 | 0 | no | 87 s |

`status`: **all prepared states as expected**. (This first run was later replaced by a reset; see "Reset and prepare, repeated" below. The API captures in `captures/` other than `status.txt` come from this first run and the presentation run.)

What was checked in the UI and API:
- **WALK-101 final report:**
  - Approved plan: $41,500 total ($33,000 purchase, $8,500 logistics), latest delivery 10 Dec against a required 15 Dec, risk 1.875.
  - Four cited passages: CTR-AURORA-2026 v2 §3 and SOP-DISR-001 v1 §3, §4, §5.
  - All four checks with values, for example "$41,500 · limit $50,000".
  - The evidence check per material claim (8 of 8 backed).
  - The decision record with approver, time and reason.
- **WALK-102 failing checks:** both plans fail only *Within the approved spend limit*. For example: "Costs $38,000, which is $8,000 over the approved spend limit of $30,000." The other three checks pass, and both plans have 9 of 9 claims backed. The further-review screen offers *Draft new plans*, *Close case* and *Escalate case*, and states that *search documents again* is not available for this reason. The consultation appears in the decision record and on the Domain Expert overview. (Capture: `captures/walk102_failed_checks.json`.)
- **WALK-103:** "Closed without a plan", with the manager's reason.

## 2 · The presentation run, end to end (walkthrough frontend, port 5175)

Done exactly as in the script:
1. **Entry page** shows *Walkthrough environment*. Chose Business User, then *Continue as Business User*.
2. **Report a disruption:** Aurora, V200, 0 units remaining, High, 1,000 units, required 15 Dec 2026, $50,000, suggested reference. Submitted: **CASE-20261125-1625**, awaiting approval, the case opened in under 10 s (warm model, free token window).
3. **Supporting documents:** "6 of 6 topics backed". *Read passage* opened CTR-AURORA-2026 v2 §3 *Force majeure and alternate sourcing* in a drawer, marked *Usable evidence · Approved · In active index* for 25 Nov 2026.
4. **Response plans:** 4 plans drafted, all eligible, with comparison ranks.
5. **Switched to Supply-Chain Manager** through the account menu. The decision centre showed 2 plans to approve and 1 further review, with the plan comparison for the most urgent approval case.
6. **Decisions tab:** selected plan 1, entered a reason, then *Approve selected plan*. The dialog read "Approve this plan? … This cannot be undone. Your reason: …". Clicked *Approve plan*. The outcome read *Plan approved*, *Final report ready*.
7. **Final report:** `GET /runs/{id}/report` returned 200 with case, checks, comparison, decision, evidence checks, retrieval and the selected scenario. (Capture: `captures/live_case_report.json`.)
8. **Switched to Compliance Reviewer:** 3 decisions, 2 approvals, 2 final reports, and evidence coverage of 10 of 10 plans (78 of 78 cited claims). The live approval and its reason are at the top of Recorded decisions.
9. **Activity History:** events grouped by day and case, with *11 hidden*. The Technical details switch reveals the generation attempts.
10. **Ask Documents** (via the API, saved as captures):
    - "When is expedited air freight allowed…" → **Evidenced**, 1 citation, 3.7 s.
    - "What is the warranty period for the V200…" → **Not Evidenced**, no citations, 3.4 s.
11. **Domain Expert overview:** "1 consultation has been recorded with you" (WALK-102), WALK-102 under further review, and 3 of 3 documents usable.

## 3 · Permissions and data integrity

- Decision attempts from the Compliance Reviewer, Business User, Domain Expert and Administrator returned **403**, with the case unchanged. This was verified on the scratch backend in the previous stage; the backend code is unchanged.
- `walkthrough_data.py reset` **refuses** any storage directory not named `storage_walkthrough` (tested against `backend/storage`: exit 1, nothing removed).
- `prepare` and `status` refuse a backend holding `DEMO-` cases.
- **Reset and reload tested:** reset removed only the walkthrough `app.db`, `checkpoints.db` (with `-wal`/`-shm`) and `index/`. `knowledge_pack/` (3 PDFs, manifest, checksums), `data/` and `tests/fixtures/` were untouched. `seed-db` and `ingest` rebuilt the walkthrough storage, and the prepare run was repeated.
- **Official dataset unchanged:** five runs (DEMO-001 awaiting approval with 0 decisions; DEMO-002 to DEMO-005 in further review). The `backend/storage/` folder was not modified.
- **No secret appears** in the captures, docs or scripts (scanned for `gsk_` and `GROQ_API_KEY`).

### Reset and prepare, repeated

After the presentation run, the environment was reset and prepared twice more, to test the procedure and to leave a clean starting state:
- **First repeat:** WALK-102's automatic redraft hit the Groq rate limit. The backend stopped safely and opened a further review with reason `rate_limited`, showing no plans. The original `status` check, which compared states only, reported it as OK. Two fixes followed:
  - `status` now also checks the review reason, and that further-review cases have plans to show.
  - `prepare` now recovers through the permitted *Draft new plans* action after a 75 s wait.
- **Second repeat (the current state):** all four cases are as expected, and the recovery wasn't needed (capture: `captures/status.txt`):

| Case | State | Plans (eligible / failing checks) | Review reason | Decisions | Consultations | Report | Time |
|---|---|---|---|---|---|---|---|
| WALK-101 | completed | 3 (3 / 0) | n/a | 1 | 0 | yes | 45 s |
| WALK-102 | manual_review | 2 (0 / 2) | insufficient_feasible_scenarios | 0 | 1 | no | 56 s |
| WALK-103 | closed | 2 (0 / 2) | insufficient_feasible_scenarios | 1 | 0 | no | 57 s |
| WALK-104 | awaiting_approval | 2 (2 / 0) | n/a | 0 | 0 | no | 11 s |

Plan titles and figures in this state differ from the presentation run in section 2 (live model output). The routes and the kinds of failure are the same.

## 4 · Test results

| Suite | Result |
|---|---|
| Frontend (Vitest, 20 files) | **148 passed** (run with `--maxWorkers=3`: under the current machine load the default worker count causes timeouts) |
| TypeScript (`tsc -b`) | passed |
| Production build (`vite build`) | passed |
| `npm audit` | 0 vulnerabilities |
| Backend default suite (`pytest`) | **872 passed**, 45 deselected (the integration and live-LLM groups below) |
| Backend integration (`pytest -m integration`: MiniLM, FAISS, PyMuPDF, subprocess restart) | **37 passed** |
| Backend live Groq (`pytest -m live_llm`) | **8 passed** (4 min, run while nothing else used the key) |
| Backend slow (`pytest -m slow`) | no tests in this group |

## 5 · Known limitations

- **Plan content varies.** Plan drafting uses a live model, so plan titles, costs and the number of eligible plans differ between runs. Routes are deterministic given the plans. If a prepared case lands differently, reset and prepare again.
- **Groq's token window is shared per key.** Back-to-back calls are paced by the backend (it waits for the window to refill), which is why WALK-104 took 87 s. Make one live submission during the talk, and don't run Groq-using tools beforehand.
- **Not prepared:** rejected or escalated decisions. They're available live from the manager's screens if asked.
- **Identification, not authentication:** the identity selector is not a login.
- **Low-resolution UI screenshots:** the browser pane was hidden during this run, so the UI captures from this run are low-resolution. The labelled backups are the API captures in `captures/` and the product screenshots in `frontend/docs/screenshots/ux/product/` (the latter from the scratch environment, with the same workflow).
