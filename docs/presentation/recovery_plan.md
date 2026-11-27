# Recovery plan

Keep this open during the presentation. Never present a screenshot as a live result: say plainly, "this is a capture from this morning's run".

## Expected response times (measured on the walkthrough environment)

| Action | Typical time | Notes |
|---|---|---|
| Page loads, role switches, reading cases | under 1 s | local backend and SQLite |
| Submitting a disruption that reaches **awaiting approval** | **10–90 s** | Live case in the verified run: under 10 s (warm model, free token window). WALK-101: 45 s. WALK-104: 87 s because the token window was nearly used up (the backend waited for it to refill) |
| Submitting one that goes to **further review** | **45–90 s** | WALK-102: 44 s, WALK-103: 53 s (initial draft plus automatic redraft) |
| First submission after starting the backend | add **30–60 s** | the document-search model loads on first use. The warm-up in the checklist avoids this |
| Manager approval → final report | 1–3 s | no model call |
| Ask Documents (evidenced answer) | ≈ 4 s | verified: 3.7 s, *Evidenced*, 1 citation |
| Ask Documents (not covered by the documents) | ≈ 3–4 s | verified: 3.4 s, *Not Evidenced*, no citations |
| Recovery analysis (WALK-102) | ≈ 5 s expected | one model call of about 4,200 prompt tokens. The calculated part takes well under a second. **Not yet timed live**: the Groq daily allowance was exhausted on the day it was built |

## Groq rate limits

- The configured model shares one tokens-per-minute window per API key (about 8,000 tokens per minute on the current tier). One plan-drafting call uses a large part of it.
- **The risk:** a second submission, a redraft or several questions within the same minute can hit the limit. NEXUS then retries once and, if still limited, stops safely. The case goes to further review with reason *rate limited*, or Ask shows *"The language model is busy"*. Nothing is invented.
- **How to manage it:**
  - Don't run `walkthrough_data.py prepare`, the official loader or any tests that call Groq during, or in the hour before, the presentation.
  - Make only **one** live submission. Leave at least a minute between that submission and the Ask questions (sections 2 and 10 of the script are about 9 minutes apart).
  - Close other sessions that use the same key.

## If the Notice Reader can't read the notice

- A busy model shows *The language model is busy* on the card; the form below is unaffected. Say "We'll type it instead," and follow the backup steps in section 2 of the script.
- Expected time: about 3 seconds (live: 2.5–3.9 s). Reading and drafting share the per-minute token window, so the submission right after a reading can wait up to about 30 seconds longer.

## If the recovery analysis shows "Policy assessment unavailable"

- The figures and plans are still exact: they come from the calculator and the four checks, not the model. Say: "The model service is busy, so NEXUS shows only the calculated options. It never guesses a policy judgement."
- A second request within 2 minutes is refused (*wait … s*); don't keep clicking.
- The analysis prepared before the talk is kept in the case's activity history. Only the newest one is shown on the tab, which is why the script re-runs it live only when Groq is clearly quiet.

## If plan drafting takes too long (over 2 minutes) or fails

1. Don't wait in silence. Say: "The model service is slow right now. The same disruption was reported this morning, so let's continue with it." Open **WALK-104** (awaiting approval) and carry on from section 3; WALK-104 has the same figures.
2. If the live case later lands in *further review* with reason *rate limited*, use it: "This shows what happens when a service fails: NEXUS stops safely and hands the case to a person."
3. Leave the live case alone. It doesn't affect the prepared cases.

## If the document approval is slow or fails

- The rebuild takes about 20 s and uses no model call. If it takes longer, keep talking through the four-eyes rule; the dialog stays open until it finishes.
- If it fails, NEXUS shows why and **applies nothing**: v1 stays current and the draft stays awaiting approval. Say: "The approval only counts once the new index is active, so a failed rebuild changes nothing." Move on to the close.
- If SOP-DISR-001 v2 is already approved (a rehearsal wasn't followed by a reset), show the detail drawer instead: v2 current, v1 superseded, and the recorded approval.

## Restarting services

Run each in its own PowerShell terminal.

**Walkthrough backend** (from `backend/`; the storage variable is essential):
```powershell
$env:SUPPLY_CHAIN_STORAGE_DIR = "$PWD\storage_walkthrough"
.\.venv\Scripts\python.exe -m uvicorn main:app --port 8002
```

**Walkthrough frontend** (from `frontend/`):
```powershell
$env:NEXUS_BACKEND_URL = "http://localhost:8002"; $env:VITE_NEXUS_ENVIRONMENT = "walkthrough"; npx vite --port 5175
```

After a restart, refresh the browser. The selected role is kept for the browser tab. The first submission after a backend restart is slower (model load).

**Check that you're on the walkthrough environment:** the header shows *Walkthrough environment*, and Disruption cases lists WALK- cases, not DEMO- cases.

## Resetting the walkthrough environment

Full procedure: [`backend/docs/walkthrough_environment.md`](../../backend/docs/walkthrough_environment.md). In short:
- Stop the walkthrough backend.
- Run `walkthrough_data.py reset --yes`, then `cli.py seed-db`, then `cli.py ingest` (with the storage variable set).
- Start the backend, then run `walkthrough_data.py prepare` (≈ 7 minutes) and check with `status`.
- Do this **before** the presentation day or at least an hour ahead, because preparation uses Groq.

The official dataset (DEMO-001 to DEMO-005) is untouched by all of this.

## Clearly labelled backups

If a live service fails completely, these captures from the verified run can be shown. Each must be introduced as a capture, not a live result.

| Situation | Backup |
|---|---|
| Submission or model unavailable | `docs/presentation/captures/` (live progress, approved case, report, audit, Q&A) from the verification run on the walkthrough environment, plus `frontend/docs/screenshots/ux/product/` |
| Ask Documents unavailable | `captures/qa_evidenced.json` and `captures/qa_insufficient.json`: actual API responses recorded during verification |
| Backend down and cannot restart | Show the prepared states with `walkthrough_data.py status` output in `captures/status.txt` |

Wherever possible, prefer showing a prepared **live** state (WALK-101 to WALK-104) over a capture: they are real records in the running system.
