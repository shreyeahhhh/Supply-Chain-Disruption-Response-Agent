# Presentation data: reset and restore the official dataset

Testing leaves extra runs in the local database: duplicates, rejected uploads, runs that hit the Groq rate limit. Use this procedure to return to a clean demonstration state with exactly the five official cases.

## What is affected

| Item | Reset by this procedure? |
|---|---|
| `storage/app.db`, `storage/checkpoints.db` (with `-wal`/`-shm`), `storage/index/` | **Yes**: local runtime files only (gitignored) |
| `data/*.csv` master data, `data/cases/*` signals and expected outcomes | No |
| `knowledge_pack/` (approved PDFs and manifest), `tests/fixtures/` | No |
| Negative fixtures DEMO-006 (stale evidence) and DEMO-007 (invalid signal) | No: kept for automated tests and **never submitted** by the loader |
| Automated tests | No: every test uses its own temporary storage |

## Steps (from `backend/`)

1. **Stop the backend** (Ctrl+C in the uvicorn terminal), or the database files stay locked on Windows.
2. **Reset the local runtime data.** The script lists what it will delete and needs `--yes`:
   ```
   python scripts/presentation_data.py reset --yes
   ```
3. **Recreate master data and the knowledge index:**
   ```
   python cli.py seed-db
   python cli.py ingest
   ```
4. **Start the backend:**
   ```
   uvicorn main:app --port 8000
   ```
5. **Load the official cases** (DEMO-001 to DEMO-005) through the HTTP API, using the real workflow and live Groq:
   ```
   python scripts/presentation_data.py load-official
   ```
   - The loader waits 90 s between submissions (`--pace-seconds`). Each of DEMO-002 to DEMO-005 makes two Groq calls (initial and automatic regeneration), so a run needs the 8,000-tokens-per-minute window to refill fully before the next one starts. With 65 s, the regeneration of the last case was rate limited in testing. The loader prints one line per case.
   - The whole load takes about 9–10 minutes.
   - If a run still shows `rate_limited` in manual review, the account was busy (another session, Q&A). Reset and load again with a longer `--pace-seconds`.
6. *(Optional, for the demo)* As the Supply-Chain Manager, approve DEMO-001 in the UI to show the completed path and the final report.

## Expected result

These are the routes in `data/cases/expected_outcomes.json`:

| Case | Expected route |
|---|---|
| DEMO-001 | awaiting manager approval (two or more distinct feasible plans) |
| DEMO-002 to DEMO-005 | automatic regeneration, then manual review (`insufficient_feasible_scenarios`) |

Live model output varies from run to run. Every route is decided by the backend's deterministic validation, and since the distinctness correction, equivalent plans (for example "Brighton 600 by air" and "Brighton 300 + 300 by air") count as one plan.
