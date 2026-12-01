# Technical checklist for the presentation

## The day before (or at least an hour ahead)

- [ ] Reset and prepare the walkthrough environment ([procedure](../../backend/docs/walkthrough_environment.md)). It takes about 7 minutes and uses Groq.
- [ ] `walkthrough_data.py status` reports **all prepared states as expected** (exit code 0).
- [ ] The walkthrough backend runs the current code (commit `13195f2` or later). On its first start it applies the database migrations up to **0005** (governance). As Administrator on http://localhost:5175, readiness shows schema version **5**.
- [ ] As Domain Expert on http://localhost:5175 → Knowledge & Documents: **Awaiting approval** shows SOP-DISR-001 v2, **not yet approved**. If a rehearsal approved it, reset and prepare the walkthrough again.
- [ ] **Prepare the recovery analysis on WALK-102:** as the Supply-Chain Manager, open WALK-102 → **Further review** → **Analyse recovery options** (one model call, about 5 s). Expected: *Spend limit $30,000 → $41,500 (cheapest compliant plan $38,000)*; *800 of 1,000 units*; Dunmore *Not permitted*. If it shows *Policy check unavailable* (Groq limit), wait at least 2 minutes and click **Analyse again**: the newest analysis is the one shown. Do this at least an hour before the talk, after `prepare`, because of the Groq daily allowance.
- [ ] The official dataset is unchanged: on http://localhost:5173 as any role, Disruption cases shows DEMO-001 (awaiting approval) and DEMO-002 to DEMO-005 (further review).
- [ ] Backend tests pass: `.\.venv\Scripts\python.exe -m pytest -q` from `backend/`.

## 15 minutes before

- [ ] The walkthrough backend (port 8002) is running **with** `SUPPLY_CHAIN_STORAGE_DIR` pointing at `storage_walkthrough`.
- [ ] The walkthrough frontend (port 5175) is running; http://localhost:5175 shows **Walkthrough environment** at the top right.
- [ ] Warm up the document-search model: as the Business User, open Ask Documents and ask one short question. This loads the model so the live submission isn't slowed. Then wait a minute for the Groq window.
- [ ] No other process is using the Groq key: no tests, no loader, no second browser session asking questions.
- [ ] Browser zoom is 100% (or 110% for a projector). The window is wide enough for the sidebar (≥ 1280 px).
- [ ] Close the Explore guide if it's open. Sign out ("All accounts") so the talk starts on the entry page.
- [ ] Open in a second window: [presentation script](presentation_script.md), [recovery plan](recovery_plan.md).
- [ ] Note the required delivery date to type: **presentation date + 20 days**.
- [ ] Open `backend/data/notices/` in a file window, so `aurora_force_majeure.pdf` can be picked quickly for section 2.
- [ ] Open `docs/presentation/architecture.svg` in a browser tab next to the app (section 1b).
- [ ] Have `docs/presentation/change_request_playbook.md` open, the code editor ready on a branch (`git switch -c cr-live`), and the backend tests runnable (`pytest -q` takes about 80 s).

## During the presentation: what to verify on screen

| Step | Must be visible |
|---|---|
| Notice Reader | *5 of 5 read from the notice*; hovering a value highlights its words; *Your decisions* empty; severity not pre-selected |
| Live submission | Progress steps turning *Done*; the case opens with "Your disruption report was submitted" |
| Evidence | At least one passage from CTR-AURORA-2026, SOP-DISR-001 or POL-SUPPLIER-003, with version and validity |
| Plans | Two or more plans with cost, delivery date, risk and comparison rank |
| Failing plan (WALK-102) | The *Within the approved spend limit* check failed, with observed and threshold values |
| Approval | Confirmation dialog; outcome *Plan approved*; *Final report ready* |
| Report | The approved plan, figures, check results, cited passages and decision record |
| Further review (WALK-102/103) | Reason, allowed actions, the consultation (102), the closed outcome with a reason (103) |
| Recovery options (WALK-102) | *Hypothetical options* label; $30,000 → $41,500 with two plans; policy badges with citation chips; Dunmore *Not permitted*; no approve button anywhere in the panel |
| Compliance | Your approval at the top of Recorded decisions; Activity History grouped by day and case |
| Q&A | An *Evidenced* answer with sources; a *Not evidenced* or *Insufficient evidence* answer for the warranty question |
| Knowledge approval | Confirm disabled until the reason has 10 characters; *Approved by Domain Expert* with the effective date and a new index build; SOP-DISR-001 v2 current, v1 *Superseded* |
| Administration (if time) | Your own row marked *you* with its role locked; settings show the API key only as *Configured* |

## Afterwards

- [ ] The live case, the manager's approval and the document approval stay in the walkthrough database. Reset and prepare again before the next presentation (then repeat the WALK-102 recovery analysis).
- [ ] Nothing to clean up in the official dataset.
