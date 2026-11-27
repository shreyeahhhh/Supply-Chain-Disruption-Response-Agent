# Walkthrough environment: setup, reset and reload

The walkthrough environment is a **separate, resettable dataset** for presenting NEXUS. It runs on its own backend instance with its own storage directory, so the official presentation dataset (DEMO-001 to DEMO-005 in `backend/storage`) is never read, written or reset by it.

| | Official presentation dataset | Walkthrough environment |
|---|---|---|
| Storage directory | `backend/storage/` | `backend/storage_walkthrough/` (gitignored) |
| Backend | `uvicorn main:app --port 8000` | same app, port **8002**, `SUPPLY_CHAIN_STORAGE_DIR` set |
| Frontend | `npm run dev` → http://localhost:5173 | `npx vite --port 5175` → http://localhost:5175 |
| Environment label in the UI | "Synthetic data" | **"Walkthrough environment"** (header and entry page) |
| Cases | DEMO-001 … DEMO-005 | WALK-101 … WALK-104, plus whatever you submit live |
| Reset tool | `scripts/presentation_data.py` | `scripts/walkthrough_data.py` (refuses any directory not named `storage_walkthrough`) |

Both instances use the same application code, master data, approved knowledge pack (`backend/knowledge_pack/`), validation rules and Groq configuration. The Groq key stays in the gitignored `backend/.env` and is never printed.

Knowledge approvals are stored per environment (`knowledge_approvals` in each `app.db`), so approving the draft SOP-DISR-001 v2 in one environment does not affect the other. **Do not approve it in the walkthrough before presenting:** the knowledge fingerprint would change and WALK-102 would offer *Search documents again* instead of *Draft new plans*. A reset clears any approval made there.

## What reset touches

| Item | Reset by `walkthrough_data.py reset`? |
|---|---|
| `backend/storage_walkthrough/app.db`, `checkpoints.db` (with `-wal`/`-shm`), `index/` | **Yes** (walkthrough runtime files only) |
| `backend/storage/` (official dataset) | **No**: the script refuses to run unless the storage directory is named `storage_walkthrough` |
| `backend/knowledge_pack/` (approved PDFs, manifest), `backend/knowledge_drafts/` | No |
| `backend/data/` (master data CSVs, `cases/`, `walkthrough/` signals) | No |
| `backend/tests/fixtures/`, application source | No |

## Prepared cases

Created only through the real workflow and permitted API calls: `POST /cases`, `POST /runs/{id}/decision`, `POST /runs/{id}/manual-review` and `POST /runs/{id}/manual-review/consultations`. Nothing is written to the database directly, no graph node is skipped, and the script never forces a route.

| Case | Signal | How it is prepared | Expected state |
|---|---|---|---|
| WALK-101 | Aurora shutdown, 1,000 units by 15 Dec, $50,000 limit | submitted → plans validated and compared → the manager approves the eligible plan with the best comparison rank, giving a reason | **completed**, final report available |
| WALK-102 | same, but a $30,000 spend limit | submitted → plans fail the spend check → automatic redraft → further review; the manager records a Domain Expert consultation | **manual_review** (open), 1 consultation |
| WALK-103 | required date 8 Dec, critical | submitted → plans fail the delivery-date check → automatic redraft → further review → the manager closes it with a reason | **closed** |
| WALK-104 | same as WALK-101 | submitted only | **awaiting_approval** (for the live approval) |

Live model output varies. If a case lands in a different state, `prepare` reports it and leaves it alone: reset and prepare again.

**Rate limits during preparation.** WALK-102 and WALK-103 need two drafting calls in quick succession (the initial draft and the automatic redraft). If the Groq token window can't fit the second one, the backend stops safely and opens a further review with reason `rate_limited`. In that case `prepare` waits 75 s for the window to refill, then uses the manager's permitted **Draft new plans** action (`POST /runs/{id}/manual-review`, `regenerate`, with a reason saying why) at most twice. That action appears in the case's audit history. Only then does it continue with the consultation or close. `status` checks the review reason as well as the state, and that further-review cases have plans to show, so a case that stopped for a rate limit is never reported as OK.

## Setup and reload (PowerShell, from `backend/`)

1. **Stop the walkthrough backend** if it is running (Ctrl+C), or the database files stay locked on Windows.
2. **Point this terminal at the walkthrough storage:**
   ```powershell
   $env:SUPPLY_CHAIN_STORAGE_DIR = "$PWD\storage_walkthrough"
   ```
3. **Reset** (lists what it removes; `--yes` confirms):
   ```powershell
   .\.venv\Scripts\python.exe scripts\walkthrough_data.py reset --yes
   ```
4. **Seed master data and build the knowledge index for this storage** (the first run downloads nothing new; embedding takes about 30 s):
   ```powershell
   .\.venv\Scripts\python.exe cli.py seed-db
   .\.venv\Scripts\python.exe cli.py ingest
   ```
5. **Start the walkthrough backend** in this terminal (the variable must be set):
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn main:app --port 8002
   ```
6. **In a second terminal (`backend/`), prepare the cases** (about 7 minutes: 90 s pacing between submissions for the Groq token window):
   ```powershell
   $env:SUPPLY_CHAIN_STORAGE_DIR = "$PWD\storage_walkthrough"
   .\.venv\Scripts\python.exe scripts\walkthrough_data.py prepare
   ```
   It prints one line per case and ends with the `status` check.
7. **Start the walkthrough frontend** (from `frontend/`):
   ```powershell
   $env:NEXUS_BACKEND_URL = "http://localhost:8002"; $env:VITE_NEXUS_ENVIRONMENT = "walkthrough"; npx vite --port 5175
   ```
   Open http://localhost:5175. The entry page and header show **Walkthrough environment**.
8. **Verify at any time:**
   ```powershell
   .\.venv\Scripts\python.exe scripts\walkthrough_data.py status
   ```
   Exit code 0 means every prepared case is in its expected state, with the expected further-review reason. Exit code 3 means at least one case differs; the line for that case says how.

`prepare` and `status` refuse to run against a backend that holds any `DEMO-` case, so they cannot change the official dataset by mistake.

## After a presentation

Cases submitted or approved live stay in the walkthrough database. Run steps 1–6 again before the next presentation for a clean, identical starting point.
