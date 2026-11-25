# NEXUS Postman collection

| File | Contents |
|---|---|
| `NEXUS.postman_collection.json` | The API journey (Postman v2.1): 46 requests in 7 folders, with tests |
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
| 6 Rejection, consultation, manual review | second case → reject → manual review; consultation by business user → 403; with a non-expert → 422; with the Domain Expert → 201; disallowed `retry_retrieval` → 409; report during review → 404; close → closed; close again → 409; **legitimate retry of the same reference after close → 201**; both runs listed |
| 7 Document Q&A | evidenced question → `Evidenced` with citations; warranty question → `Not Evidenced` or `Insufficient Evidence`; too-short question → 422 |

## Variables

- **Environment:** `baseUrl`, `managerId` (U-MGR-01), `businessUserId` (U-BIZ-01), `expertId` (U-EXP-01), `complianceId` (U-CMP-01), `adminId` (U-ADM-01), `inactiveManagerId` (U-MGR-02).
- **Captured by tests:** `runId`, `scenarioId`, `reviewRunId`, `chunkId`.
- **Case references:** the *Health* request sets fresh `caseRef`, `reviewCaseRef` and `badCaseRef` values (`PM-<timestamp>-A/B/X`), so the collection can be re-run against the same database without hitting duplicate protection.
- **`groqPauseMs`** (collection variable, default 65000): the pause before the second and third model-calling requests and the first Q&A request. It lets the Groq tokens-per-minute window refill. Lower it only if your Groq account has a higher limit.

## Expected behaviour and timings

- **Model calls:** four requests call the real model: three case submissions and the evidenced question. With the pauses, a full run takes about 4–5 minutes.
- **Live output varies:** a submission normally reaches `awaiting_approval`. If the provider's rate limit is hit, the case goes to `manual_review` with reason `rate_limited`. The *Approve the eligible plan* request then can't succeed; wait a minute and run the collection again.
- **Scripted tests:** all assertions are in each request's *Tests* tab.
