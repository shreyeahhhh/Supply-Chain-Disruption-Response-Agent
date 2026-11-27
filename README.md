# NEXUS: Supply Chain Disruption Response Agent

**An evidence-grounded, human-controlled disruption response platform**, built against the *Supply Chain Disruption Response Agent BRD v1.3* (16 November 2026).

A business user reports a supplier disruption. NEXUS then:
- gathers the supplier, stock and logistics context;
- retrieves passages from **approved, currently valid** company documents;
- asks a language model to draft alternative response plans;
- **recalculates every figure and runs four deterministic checks** on each plan;
- requires every material claim to cite a usable passage;
- ranks the eligible plans for information;
- **pauses for a Supply-Chain Manager's decision.**

Only after an approval with a recorded reason is a final, evidence-linked report produced. Everything is stored for audit.

> **The model proposes, deterministic rules decide what is eligible, a person decides what happens, and everything is recorded with its evidence.**

All data is **synthetic**: one item, five suppliers, three logistics options, three approved documents and seeded users. The identity selector is **identification, not authentication** (see [Security](#security-model)).

---

## Contents

- [Problem and solution](#problem-and-solution)
- [What is implemented](#what-is-implemented)
- [Architecture](#architecture)
- [Technology stack](#technology-stack)
- [The workflow](#the-workflow)
- [Setup](#setup)
- [Configuration](#configuration)
- [Running and the synthetic accounts](#running-and-the-synthetic-accounts)
- [Testing](#testing)
- [Repository layout](#repository-layout)
- [Security model](#security-model)
- [Limitations](#limitations)
- [Legacy baseline and attribution](#legacy-baseline-and-attribution)

---

## Problem and solution

When a supplier fails, a team must quickly find a response that:
- arrives by the required date;
- stays within the approved budget;
- uses only approved suppliers;
- follows the company's contracts and procedures.

Doing this by hand is slow and error-prone, and hard to audit afterwards. A general-purpose chatbot can produce a convincing but wrong plan: an invented supplier, a miscalculated cost, or a cited clause that doesn't exist.

**NEXUS lets the model propose, but never trusts it:**
- the model chooses only among IDs the backend allows;
- all figures are computed in Python;
- four checks decide eligibility;
- each claim must be backed by an approved passage that grants the right permission;
- a manager decides, with a reason, before anything is selected or reported.

## What is implemented

| Capability | Status |
|---|---|
| Signal intake with file-type, size and strict schema validation; controlled-error path for invalid input | Implemented |
| Supplier, inventory and logistics context, with data flags for missing or inconsistent data | Implemented |
| Ingestion of up to three approved PDFs (PyMuPDF), chunking (700 / 80), MiniLM embeddings, FAISS index | Implemented |
| Top-3 retrieval per query, with source metadata and date-based document validity | Implemented |
| Not Evidenced / Insufficient Evidence / stale-source handling, routed to manual review | Implemented |
| Scenario generation (≥ 2 plans) with strict JSON-schema output, validated before storage | Implemented |
| Four deterministic checks (stock, delivery date, spend limit, supplier allowlist) and per-claim evidence checks | Implemented |
| Feasibility = all four checks pass AND evidence-supported (enforced in Python, at the API and in the database) | Implemented |
| Risk comparison of feasible plans (information only, never selects) | Implemented |
| LangGraph state graph with the 8 BRD nodes plus `manual_review` and `controlled_error`, conditional routing, bounded loops | Implemented |
| Human interrupt at manager approval and manual review; resume after a backend restart (SQLite checkpointer) | Implemented |
| Approve / reject / request changes; manual review retry, close or escalate; recorded Domain Expert consultation | Implemented |
| Final evidence-linked report, only after approval | Implemented |
| Append-only audit records (node events, evidence, check results, decisions, consultations) | Implemented |
| Document Q&A with citations and Evidenced / Insufficient Evidence / Not Evidenced statuses | Implemented |
| Duplicate case-reference protection (409; retries allowed after failed, closed or escalated runs) | Implemented |
| **Notice Reader**: start a report from a supplier's letter (text PDF or pasted text). Every value is tied to the notice's own words and verified in Python; buyer decisions are never read from a notice; instruction-like text is ignored. Read-only | Implemented |
| **Recovery Advisor**: when fewer than two plans pass the checks, the smallest change that would give two compliant plans (computed exactly), with a cited policy assessment by the model. Advisory only | Implemented |
| **Knowledge approval in the app**: the Domain Expert previews a draft document version, then approves (index rebuilt, new build active), rejects or retires it, each with a reason. Four eyes: whoever prepared a draft cannot approve it | Implemented |
| **Administration in the app**: the Administrator adds users, changes roles, deactivates or reactivates (never deletes), and changes five approved model and workflow settings as new versions. Every change has a reason and an append-only record | Implemented |
| React frontend with five role workspaces | Implemented |
| Postman collection (`backend/postman/`) | Implemented |
| Secure authentication (SSO / OAuth) | **Not implemented**: the `X-User-Id` header identifies, but doesn't authenticate |
| Predictive machine learning (e.g. delay forecasting) | **Not implemented** (an optional stretch item in the BRD) |
| Optimisation (e.g. OR-Tools), multi-agent orchestration, ERP/WMS integration | **Not implemented** |
| Production deployment (PostgreSQL, queues, monitoring, cloud) | **Not implemented**: a local single-process prototype |

## Architecture

The full description is in **[ARCHITECTURE.md](ARCHITECTURE.md)**. In short:

```mermaid
flowchart LR
  UI["React frontend<br/>(Vite, TypeScript)"] -- "/api proxy · X-User-Id" --> API["FastAPI backend"]
  API --> G["LangGraph workflow<br/>8 BRD nodes + 2 control nodes"]
  G -- checkpoints --> CK[("checkpoints.db<br/>SQLite")]
  G --> DB[("app.db<br/>SQLite: runs, evidence,<br/>checks, decisions, reports")]
  G --> R["Retrieval<br/>MiniLM + FAISS (top-3)"]
  R --> IDX[("FAISS index<br/>approved documents")]
  G --> LLM["Groq LLM<br/>scenario drafting only"]
  API --> QA["Document Q&A"] --> R
  QA --> LLM
  API --> RA["Recovery Advisor<br/>(further review)"] --> LLM
  API --> NR["Notice Reader<br/>(report intake)"] --> LLM
```

## Technology stack

| Layer | Choice (BRD §8) |
|---|---|
| Frontend | React 18 + TypeScript, Vite, React Router, TanStack Query, CSS Modules |
| Backend | Python 3.11+ (developed on 3.12), FastAPI, Pydantic |
| Workflow | LangGraph `StateGraph` with `langgraph-checkpoint-sqlite` |
| Database | SQLite (two files: application data and graph checkpoints), forward-only SQL migrations |
| Documents and data | PyMuPDF (PDF text), pandas (CSV master data) |
| Embeddings | `sentence-transformers/all-MiniLM-L6-v2` (384 dimensions), fixed |
| Vector store | FAISS (`IndexFlatIP`), top-3 retrieval |
| LLM | Groq, `openai/gpt-oss-120b`, reasoning effort "low"; one provider |
| Testing | Pytest (unit, API, graph, persistence, integration, live), Vitest + React Testing Library, Postman / Newman |

## The workflow

```
Signal Intake → Supplier Context → Policy Retrieval → Scenario Generation → Constraint Validation
             → Risk Comparison → Manager Approval (interrupt) → Reporting
```

| Node | What it does |
|---|---|
| **1 Signal Intake** | Validates the uploaded JSON (type, size, UTF-8, strict schema, known supplier and item), stores the disruption. Invalid input goes to **controlled error** |
| **2 Supplier Context** | Loads supplier capacity, lead times, prices, allowlist status, stock and reorder level, and logistics options. Flags missing or inconsistent data |
| **3 Policy Retrieval** | Runs a query per required permission (alternate sourcing, standard freight, air freight, on-hand stock, allowlist, spend control, plus document-type coverage). Takes the top 3 chunks per query and checks each document's validity on the signal date. Missing or stale evidence goes to **manual review** |
| **4 Scenario Generation** | Asks the model for at least two plans. The schema restricts suppliers, freight and citations to backend-allowed IDs. Output is schema-validated; model or provider failures go to manual review |
| **5 Constraint Validation** | Recomputes cost, delivery dates and risk. Runs the four checks and the per-claim evidence checks. Two or more distinct feasible plans go to comparison; otherwise **redraft** (max 2 attempts), then manual review |
| **6 Risk Comparison** | Ranks feasible plans (0.4 cost, 0.3 lead time, 0.3 risk, min-max normalised) with a rationale. Never selects a plan |
| **7 Manager Approval** | **`interrupt()`**: the run pauses until a Supply-Chain Manager records approve, reject or request changes, with a reason of at least 10 characters. Reject goes to manual review; request changes redrafts, or goes to manual review once the budget is spent |
| **8 Reporting** | Builds the final report only after approval: the selected plan, citations, check results and the decision |
| *manual_review* | **`interrupt()`**: the manager may search the documents again (only if the approved documents changed), draft new plans (max 2 further-review retries), close or escalate. Each action needs a reason; Domain Expert consultations can be recorded. When fewer than two plans passed the checks, the manager can ask the **Recovery Advisor** (below). Nothing is selected or reported meanwhile |
| *controlled_error* | Terminal safe stop for invalid input or unrecoverable failures |

**The four deterministic checks** (any failure makes a plan infeasible):

| Check | Passes when |
|---|---|
| Stock | Planned units ≥ demand; on-hand use ≤ stock above the reorder level; each supplier's quantity ≤ its capacity |
| Delivery date | Every action arrives on or before the required date (supplier lead time + transit) |
| Spend limit | Total cost (purchase + freight) ≤ the approved spend limit |
| Supplier allowlist | Every supplier is approved |

**Recovery Advisor** (design: [`docs/design/recovery_advisor.md`](docs/design/recovery_advisor.md)). When a case is in further review because fewer than two plans passed the checks, a Supply-Chain Manager can click *Analyse recovery options*:

1. **Deterministic search.** NEXUS tries every combination of evidence-backed approved supplier and freight option, filled cheapest first, on a *hypothetical copy* of the case. It finds the smallest change that would give at least two compliant plans: a higher spend limit, a later required date, a smaller quantity, both date and limit, or (shown as not permitted) a non-approved supplier. Every resulting plan is verified with the same calculator and four checks.
2. **Policy assessment.** The model reads the run's retrieved, approved passages and says, for each change, whether policy permits it, needs new authorisation, forbids it or doesn't address it, with citations (strict schema; option and passage IDs are enums).
3. **Python validation.** Citations must be usable passages of the run. Any number in an explanation must appear in the calculated facts. Overrides: a non-approved supplier is always *not permitted*, and a change to a value set by the disruption notice is never *permitted*. If the model fails, the exact options are still shown.

The analysis changes nothing in the case: no status, decision, selection or retry. It is stored append-only (`recovery_analyses`) and appears in the case history. A change is made by closing the case and submitting a revised report; *Prepare revised report* pre-fills it.

**Notice Reader** (design: [`docs/design/notice_reader.md`](docs/design/notice_reader.md)). On *Report a disruption*, a user can drop a supplier's notice (text-based PDF or `.txt`, or paste the text):

- **One model call** with a strict schema: supplier and item can only be master-data IDs, severity one of four values, and every field comes with the quote it was read from.
- **Quote or nothing** (Python): a value is kept only if its quote occurs in the notice and the value follows from it (supplier name or ID in the quote, the item code, the number or a "cannot supply" phrase, the parsed date). Every number in the model's summary must appear in the notice. Values quoted from instruction-like text ("ignore your instructions…") are rejected and the text is marked.
- **The supplier describes; the buyer decides:** required date, spend limit and case reference are never read from a notice; quantity comes from the inventory record; severity is only a suggestion the user confirms.
- **Read-only:** no run, no database write, never added to the knowledge index. *Continue* fills the normal form, and Signal Intake validates the submission as always. Samples: `backend/data/notices/`.

## Setup

**Prerequisites:** Python 3.11+, Node.js 20+, and a Groq API key for scenario drafting and Q&A.

```powershell
# backend
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env          # then set GROQ_API_KEY in backend\.env (never commit it)
.\.venv\Scripts\python.exe cli.py seed-db    # synthetic master data and users
.\.venv\Scripts\python.exe cli.py ingest     # index the approved knowledge pack
.\.venv\Scripts\python.exe -m uvicorn main:app --port 8000
```

```powershell
# frontend (second terminal)
cd frontend
npm install
npm run dev                     # http://localhost:5173 (proxies /api to http://localhost:8000)
```

The first submission after starting the backend is slower, because the embedding model loads on first use.

## Configuration

Settings are read from environment variables or `backend/.env` (`backend/config/settings.py`). Main options:

| Variable | Default | Meaning |
|---|---|---|
| `GROQ_API_KEY` | none | Required for drafting and Q&A. Held as a secret, never logged or returned |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | The one approved model |
| `SUPPLY_CHAIN_STORAGE_DIR` | `backend/storage` | Where `app.db`, `checkpoints.db` and the FAISS index live (used for separate walkthrough or scratch environments) |
| `MAX_SCENARIO_ATTEMPTS` / `MAX_MANUAL_REVIEW_RETRIES` | 2 / 2 | Bounds on redrafts and further-review retries (defaults; the Administrator can save a new version in the app) |
| `GROQ_APPROVED_MODELS` | the configured model | Comma-separated list the Administrator may choose from in the app |
| `KNOWLEDGE_DRAFTS_DIR` | `backend/knowledge_drafts` | Draft document versions awaiting the Domain Expert |
| `NEXUS_BACKEND_URL` (frontend) | `http://localhost:8000` | Backend the dev proxy forwards `/api` to |
| `VITE_NEXUS_ENVIRONMENT` (frontend) | none | `walkthrough` labels the separate walkthrough dataset in the UI |

Embedding model, vector store and top-k are fixed by the BRD and not configurable.

## Running and the synthetic accounts

Pick an account on the entry page. These are seeded, synthetic identities (`backend/data/users.csv`):

| User ID | Role | Can |
|---|---|---|
| `U-BIZ-01` | Business User | Report disruptions; follow cases; read plans, evidence and reports; ask documents |
| `U-MGR-01` | Supply-Chain Manager | Everything above, plus approve / reject / request changes, resolve manual reviews, record consultations, request recovery analyses |
| `U-EXP-01` | Domain Expert | Read cases, evidence and documents; see consultations recorded with them; approve, reject or retire knowledge documents |
| `U-CMP-01` | Compliance Reviewer | Read-only: decisions, reports, evidence coverage, the full activity history, the administration and approval history |
| `U-ADM-01` | Administrator | Platform readiness (`/ready`); manage users and the five approved settings (*System → Users / Settings*); see drafts but never approve them |
| `U-MGR-02` | Supply-Chain Manager (deactivated) | Nothing: rejected with 401 |

Roles are enforced by the backend on every request (403 when not permitted).

**Datasets:**
- **Official presentation cases:** DEMO-001 … DEMO-005 are loaded through the real workflow with `backend/scripts/presentation_data.py` (see `backend/docs/presentation_data.md`). DEMO-006 and DEMO-007 are negative test fixtures only.
- **Walkthrough environment:** a separate, resettable dataset (WALK-101 … WALK-104) is described in `backend/docs/walkthrough_environment.md`.
- **Presentation material:** in `docs/presentation/`.

**Case references are unique while in use.** A case reference may have only one run that is in progress, awaiting approval, in manual review or completed. A second submission returns **409 `duplicate_case_reference`**, with the existing run's ID, and creates no run. A new run for the same reference is allowed once earlier runs are failed, closed or escalated.

## Testing

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q                    # unit, API, graph, persistence (scripted LLM; no network)
.\.venv\Scripts\python.exe -m pytest -q -m integration     # real MiniLM, FAISS, PyMuPDF, restart-and-resume subprocess
.\.venv\Scripts\python.exe -m pytest -q -m live_llm        # real Groq calls (needs GROQ_API_KEY; uses tokens)
```

```powershell
cd frontend
npm test
npm run typecheck
npm run build
```

- **Postman:** see [`backend/postman/README.md`](backend/postman/README.md). Run it against a scratch backend, because it creates runs.
- **Scripted model in the default suite:** most workflow tests use a scripted LLM, so they verify routing, validation and persistence deterministically. Only the `live_llm` group exercises the real model.

## Repository layout

```
backend/            FastAPI app, LangGraph workflow, RAG, validation, persistence, tests, Postman
  graph/            state, nodes, routing table, runner (start, decide, review)
  services/         retrieval, ingestion, scenario generation, calculator, checks, comparison, Q&A, recovery advisor
  persistence/      SQLite database layer, repositories, migrations runner
  db/migrations/    SQL schema (0001 initial, 0002 consultations, 0003 case-reference claims, 0004 recovery analyses, 0005 governance)
  knowledge_pack/   the three approved synthetic PDFs and their manifest
  knowledge_drafts/ draft versions awaiting the Domain Expert (SOP-DISR-001 v2), with their own manifest
  data/             synthetic master data, official cases, walkthrough signals
  docs/             API reference and development reports (T7–T10), dataset procedures
frontend/           React application (role workspaces, case workspace, knowledge, activity)
  docs/             frontend development reports (stages 2–5, UX refinement, redesign) with their screenshots
docs/               baseline record, development reports (T1–T6), presentation pack
  design/           designs of the Recovery Advisor, Notice Reader, administration and knowledge approval
  evaluation/       judge-style evaluation against the BRD
  repository_audit.md  file audit and cleanup record
legacy/             the original third-party repository this project started from (not used by NEXUS)
ARCHITECTURE.md     how the implementation works
```

## Security model

- **Identity:** the frontend sends `X-User-Id`. The backend checks that the user exists and is active, and enforces the role on every route. **This is identification, not authentication**: anyone who can reach the API can claim any seeded identity. Production would need SSO / OAuth in front of the same role model.
- **In-app administration makes the identity caveat sharper:** anyone who can reach the API can claim the Administrator ID and change users or settings. Every change is recorded with a reason, the API key is never editable or shown, evidence settings are not editable, and a running or paused case keeps its settings. Running `seed-db` after an in-app user change is refused as a conflict rather than overwriting it.
- **Secrets:** the Groq key lives only in the gitignored `backend/.env`, as a `SecretStr`. It is excluded from logs, API responses and persisted configuration.
- **Input:** uploads must be JSON of at most 64 KB with a strict schema (extra fields are rejected).
- **Untrusted content:** document and question text is wrapped in delimited, untrusted blocks. The model's output schema restricts IDs to backend-allowed values. Routing never reads model or document text.
- **Persistence:** parameterised SQL; the FAISS index is loaded without pickle and checksum-verified. Audit tables are append-only, enforced by triggers.

## Limitations

- **Toy-scale data:** synthetic data and a small knowledge pack (3 documents, 15 chunks). Retrieval metrics in the development reports were measured on that self-authored pack and are **not** a general accuracy claim.
- **Narrow model role:** the model's choices are restricted to approved, evidence-backed suppliers and freight options, so with this data its decision space is small. The design deliberately trades model freedom for safety.
- **Single provider:** Groq. The account limit of about 8,000 tokens a minute can delay or stop drafting. NEXUS then routes the case to manual review (`rate_limited`) rather than guessing.
- **SQLite, single process:** one shared connection per process with explicit `BEGIN IMMEDIATE` transactions. Not designed for multi-instance deployment.
- **No authentication.** User management is in the app, but identity is still identification only.
- **Knowledge drafts are registered on disk** (PDF and manifest); there is no in-app upload or section and tag authoring.
- **No predictive ML, optimisation or multi-agent orchestration.**
- **Dashboard summaries cover recent cases only** (20 for dashboards, 40 for Activity History), because there is no aggregate endpoint.

## Legacy baseline and attribution

This repository started from the public project **[Parthkh28/supply-chain-genai-agent](https://github.com/Parthkh28/supply-chain-genai-agent)** (commit `8936869`). It is recorded unmodified in commit `7cc84db` and documented in [`docs/baseline_repository_state.md`](docs/baseline_repository_state.md).

Its files, including its XGBoost models, notebook and original README, are kept unchanged in **[`legacy/`](legacy/LEGACY_NOTICE.md)**. Credit for them belongs to their original author. **They are not used by NEXUS**, and NEXUS makes no claim to their features. NEXUS is the code in `backend/` and `frontend/`.
