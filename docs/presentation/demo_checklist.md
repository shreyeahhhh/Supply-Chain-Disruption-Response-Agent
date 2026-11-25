# Technical checklist for the presentation

## The day before (or at least an hour ahead)

- [ ] Reset and prepare the walkthrough environment ([procedure](../../backend/docs/walkthrough_environment.md)). It takes about 7 minutes and uses Groq.
- [ ] `walkthrough_data.py status` reports **all prepared states as expected** (exit code 0).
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

## During the presentation: what to verify on screen

| Step | Must be visible |
|---|---|
| Live submission | Progress steps turning *Done*; the case opens with "Your disruption report was submitted" |
| Evidence | At least one passage from CTR-AURORA-2026, SOP-DISR-001 or POL-SUPPLIER-003, with version and validity |
| Plans | Two or more plans with cost, delivery date, risk and comparison rank |
| Failing plan (WALK-102) | The *Within the approved spend limit* check failed, with observed and threshold values |
| Approval | Confirmation dialog; outcome *Plan approved*; *Final report ready* |
| Report | The approved plan, figures, check results, cited passages and decision record |
| Further review (WALK-102/103) | Reason, allowed actions, the consultation (102), the closed outcome with a reason (103) |
| Compliance | Your approval at the top of Recorded decisions; Activity History grouped by day and case |
| Q&A | An *Evidenced* answer with sources; a *Not evidenced* or *Insufficient evidence* answer for the warranty question |

## Afterwards

- [ ] The live case and approval stay in the walkthrough database. Reset and prepare again before the next presentation.
- [ ] Nothing to clean up in the official dataset.
