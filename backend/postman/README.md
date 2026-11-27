# NEXUS Postman collection

| File | Contents |
|---|---|
| `NEXUS.postman_collection.json` | The API journey (Postman v2.1): 68 requests in 10 folders, with tests |
| `NEXUS.postman_environment.json` | `baseUrl` and the synthetic user IDs |
| `build_collection.py` | Regenerates both files: `python postman/build_collection.py` from `backend/` |

**Run it against a scratch or walkthrough backend, never the official presentation database.** The collection creates runs, decisions, a consultation and a closed case. No API keys or credentials are involved: identity is the `X-User-Id` header (identification only, not authentication).

## Prepare a scratch backend (PowerShell, from `backend/`)

```powershell
$env:SUPPLY_CHAIN_STORAGE_DIR = "$PWD\..\..\nexus-scratch"   # any empty folder outside the official storage
.\.venv\Scripts\python.exe cli.py seed-db
.\.venv\Scripts\python.exe cli.py ingest
.\.venv\Scripts\python.exe -m uvicorn main:app --port 8001
```

The Groq key is read by the backend from `backend/.env`. The collection never needs it.

## Import and run

**In Postman:**
1. *Import* both JSON files.
2. Select the environment **NEXUS scratch (local)**. Set `baseUrl` if your backend isn't on `http://localhost:8001`.
3. Run the whole collection with the Collection Runner, **in order**: later requests use IDs captured by earlier ones.

**From the command line** (Newman):

```powershell
npx newman run NEXUS.postman_collection.json -e NEXUS.postman_environment.json --timeout-request 300000
```

## What it covers

| Folder | Requests |
|---|---|
| 1 Health, identity, readiness | `/health`, `/identities`, `/me` (valid, unknown → 401, deactivated → 401), `/ready` (admin 200, business user 403) |
| 2 Reference and knowledge sources | `/reference`, `/knowledge/sources` (today, and `as_of` a date) |
| 3 Case submission | `POST /cases` (201, captures `runId`, `scenarioId`); duplicate reference → **409 `duplicate_case_reference`**; compliance reviewer → 403; `.txt` → 422; malformed JSON → 422; unknown supplier → 422; extra field → 422 |
| 4 Runs | list, filter by `case_id`, detail (captures `chunkId`), history, `/knowledge/chunks/{chunkId}`, report before approval → 404, unknown run → 404 |
| 5 Manager decision | business user → 403; short rationale → 422; no scenario → 422; unknown scenario → 409; approve → completed; approve again → 409; final report 200; resubmitting the completed reference → 409 |
| 6 Rejection, consultation, manual review | second case → reject → manual review; consultation by business user → 403; with a non-expert → 422; with the Domain Expert → 201; recovery analysis on a rejected case → 409; disallowed `retry_retrieval` → 409; report during review → 404; close → closed; close again → 409; **legitimate retry of the same reference after close → 201**; both runs listed |
| 7 Document Q&A | evidenced question → `Evidenced` with citations; warranty question → `Not Evidenced` or `Insufficient Evidence`; too-short question → 422 |
| 10 Administration and knowledge approval | users (admin 200, manager 403), add a user with a fresh ID → 201, deactivate yourself → 403, settings (five approved, key state only), evidence setting → 422, history shows the new user, drafts listed for the Domain Expert, approve as admin → 403. Approving a draft rebuilds the index, so it is covered by the automated tests rather than this re-runnable collection |
| 9 Notice Reader | read the Aurora notice (pasted) → supplier, item, 0 units, 1 Dec 2026, every value's quote found in the text, no buyer decisions, quantity from the inventory record; compliance → 403; empty → 422 |
| 8 Recovery Advisor | over-budget case ($30,000 limit) → further review; business user → 403; **analyse → 201** (two plans need $41,500, cheapest $38,000; unapproved supplier never permitted; citations present); again at once → 429; list and history show it; run unchanged; close; analysis after close → 409. If a live rate limit, timeout or invalid draft gives the case another review reason, the folder checks the designed refusal instead (analysis → 409, nothing stored) and the test names show the reason |

## Variables

- **Environment:** `baseUrl`, `managerId` (U-MGR-01), `businessUserId` (U-BIZ-01), `expertId` (U-EXP-01), `complianceId` (U-CMP-01), `adminId` (U-ADM-01), `inactiveManagerId` (U-MGR-02).
- **Captured by tests:** `runId`, `scenarioId`, `reviewRunId`, `recoveryRunId`, `chunkId`.
- **Case references:** the *Health* request sets fresh `caseRef`, `reviewCaseRef`, `recoveryCaseRef` and `badCaseRef` values (`PM-<timestamp>-A/B/R/X`), so the collection can be re-run against the same database without hitting duplicate protection.
- **`groqPauseMs`** (collection variable, default 65000): the pause before each later model-calling request (submissions, the first Q&A request, the recovery analysis). It lets the Groq tokens-per-minute window refill. Lower it only if your Groq account has a higher limit.

## Expected behaviour and timings

- **Model calls:** six requests call the real model: four case submissions (the over-budget one makes two calls: a draft and an automatic redraft), the evidenced question and the recovery analysis. With the pauses, a full run takes about 7–8 minutes.
- **Live output varies:** a submission normally reaches `awaiting_approval`. If the provider's rate limit is hit, the case goes to `manual_review` with reason `rate_limited`. The *Approve the eligible plan* request then can't succeed; wait a minute and run the collection again. The same applies to folder 8: its draft and automatic redraft come close together, so on an 8,000-tokens-a-minute account the case may stop at `rate_limited`, and the analysis then returns 409.
- **Scripted tests:** all assertions are in each request's *Tests* tab.
