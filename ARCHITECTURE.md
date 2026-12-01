# NEXUS architecture

This document describes the implementation as it is in `backend/` and `frontend/`. File references point at the code that implements each part. It describes current behaviour only, with no planned features.

---

## 1. System overview

```mermaid
flowchart TB
  subgraph Browser
    FE["React SPA (frontend/)<br/>role workspaces, case workspace,<br/>knowledge, activity"]
  end
  subgraph Backend["FastAPI process (backend/main.py)"]
    RT["Routers<br/>workflow · knowledge · identity · health · reference"]
    SEC["require_roles()<br/>X-User-Id → active user → role check"]
    RUN["WorkflowRunner (graph/runner.py)<br/>start · decide · review"]
    G["LangGraph StateGraph (graph/builder.py)"]
    SVC["Services<br/>retrieval · scenario generation · calculator ·<br/>constraint checks · evidence validator · comparison · Q&A ·<br/>recovery advisor"]
    REPO["Repositories (persistence/repositories)"]
  end
  APPDB[("app.db (SQLite)<br/>business and audit records")]
  CKDB[("checkpoints.db (SQLite)<br/>LangGraph checkpoints")]
  IDX[("FAISS index + chunk metadata<br/>storage/index")]
  GROQ["Groq API<br/>openai/gpt-oss-120b"]
  FE -- "/api/* (Vite proxy)" --> RT
  RT --> SEC --> RUN --> G
  RT -. "recovery analysis (advisory, no state change)" .-> SVC
  G --> SVC
  SVC --> REPO --> APPDB
  G -. checkpointer .-> CKDB
  SVC --> IDX
  SVC -- "drafting, Q&A, recovery policy assessment" --> GROQ
```

| Component | Responsibility |
|---|---|
| `frontend/` | Presentation only. Never calculates feasibility, ranks or selects plans, or changes workflow state; every decision is a backend call |
| `backend/routers/` | HTTP contract (Pydantic request and response models), role checks, error mapping (`routers/errors.py`) |
| `backend/graph/runner.py` | Starts runs, resumes them with a manager or reviewer decision (`Command(resume=…)`), validates every resume request before touching the graph |
| `backend/graph/` | The workflow: typed state (`state.py`), nodes (`nodes/`), static routing table (`routing.py`), assembly (`builder.py`) |
| `backend/services/` | Deterministic business logic, retrieval and the four LLM uses (drafting, Q&A, recovery policy assessment, notice reading) |
| `backend/persistence/` | One SQLite connection per process, explicit `BEGIN IMMEDIATE` transactions, repositories, forward-only migrations |

---

## 2. The LangGraph workflow

The graph is predefined (BRD §15): 8 BRD nodes plus 2 control nodes. It is built from `NodeName` in `graph/builder.py`, with conditional edges from the table in `graph/routing.py`. Every router reads only `state["route"]`, which nodes set from deterministic results. An unknown route goes to `controlled_error` (fail closed). Recursion limit: 60; the attempt counters bound the loops.

```mermaid
stateDiagram-v2
  [*] --> signal_intake
  signal_intake --> supplier_context: ok
  signal_intake --> controlled_error: controlled_error
  supplier_context --> policy_retrieval: ok
  supplier_context --> controlled_error: controlled_error
  policy_retrieval --> scenario_generation: ok
  policy_retrieval --> manual_review: manual_review
  policy_retrieval --> controlled_error: controlled_error
  scenario_generation --> constraint_validation: ok
  scenario_generation --> manual_review: manual_review
  scenario_generation --> controlled_error: controlled_error
  constraint_validation --> risk_comparison: ok
  constraint_validation --> scenario_generation: regenerate
  constraint_validation --> manual_review: manual_review
  constraint_validation --> controlled_error: controlled_error
  risk_comparison --> manager_approval: ok
  risk_comparison --> controlled_error: controlled_error
  manager_approval --> reporting: approve
  manager_approval --> scenario_generation: regenerate
  manager_approval --> manual_review: manual_review
  manager_approval --> controlled_error: controlled_error
  reporting --> [*]: ok
  reporting --> controlled_error: controlled_error
  manual_review --> policy_retrieval: retry_retrieval
  manual_review --> scenario_generation: regenerate
  manual_review --> [*]: close / escalate
  manual_review --> controlled_error: controlled_error
  controlled_error --> [*]
```

### Node responsibilities (`graph/nodes/workflow.py`, `graph/nodes/supplier_context.py`)

| Node | Reads | Writes / decides |
|---|---|---|
| `signal_intake` | Uploaded bytes, filename, content type | Rejects a non-`.json` name, a non-`application/json` type, more than 64 KB, non-UTF-8, malformed JSON, schema violations (`extra="forbid"`) and unknown supplier or item. Stores the `disruptions` row |
| `supplier_context` | Master data | Supplier capacity, lead time, price, allowlist status, risk; stock and reorder level; logistics options. Records `data_flags` for missing or inconsistent data |
| `policy_retrieval` | Case, active index | Retrieval queries, top-3 hits each, validity per hit, per-query and overall assessment. Missing, stale or outdated evidence → `manual_review` |
| `scenario_generation` | Case, context, usable evidence, feedback | One Groq call; the output is schema-validated. Invalid output, provider error, rate limit or over-budget prompt → `manual_review` |
| `constraint_validation` | Proposals | Figures, the four checks, evidence checks, feasibility. Two or more distinct feasible plans → `ok`. Otherwise `regenerate` while the attempt budget remains, then `manual_review` (`insufficient_feasible_scenarios`) |
| `risk_comparison` | Feasible plans | Ranking and rationale. Never selects |
| `manager_approval` | Comparison, plans, checks | **`interrupt()`**, then records the decision. Approve → `reporting`; request changes → `regenerate` (or `manual_review` when the budget is exhausted); reject → `manual_review` (`manager_rejected`) |
| `reporting` | Approved selection | Stores the final report (`reports`) |
| `manual_review` | Open review case | **`interrupt()`**. Applies `retry_retrieval`, `regenerate`, `close` or `escalate`, whichever the policy allows (`graph/review_policy.py`) |
| `controlled_error` | Error | Marks the run `failed`; terminal |

### Shared state (`graph/state.py`)

The state is a typed dictionary. It holds:
- **Input and configuration:** `run_id`, `actor_id`, `config` and `model_config` (non-secret), `raw_input`, `case_input`.
- **Context:** `supplier_context`, `data_flags`.
- **Knowledge:** `knowledge_refs`, `index_metadata`, `retrieval_round`, `retrieval_queries`, `retrieved_evidence`, `usable_chunk_ids`, `evidence_assessment`.
- **Generation and validation:** the drafting counters (`budget_seq`, `attempt_in_budget`, `total_generation_attempts`), `pending_generation_trigger`, `generation_feedback`, `scenarios`, `constraint_results`, `evidence_checks`, `feasible_scenario_ids`, `comparison`.
- **Decisions and outcome:** `decision_seq`, `manager_decision`, `review_seq`, `manual_review_retries_used`, `manual_review`, `selected_scenario_id`, `workflow_status`, `route`, `error`, `final_report`, `node_history`.

### Interrupt, resume and restart safety

```mermaid
sequenceDiagram
  participant UI as Frontend
  participant API as FastAPI
  participant R as WorkflowRunner
  participant G as LangGraph
  participant CK as checkpoints.db
  participant DB as app.db
  UI->>API: POST /cases (multipart file)
  API->>R: start()
  R->>DB: claim case reference + create run (one transaction)
  R->>G: invoke(initial state, thread_id = run_id)
  G->>DB: node events, evidence, plans, checks, comparison
  G->>CK: checkpoint after each step
  G-->>R: interrupt() at manager_approval
  R-->>API: snapshot (awaiting_approval, pending_action)
  API-->>UI: 201 run_id, status, pending_action
  Note over API,CK: the backend may stop and restart here
  UI->>API: POST /runs/{id}/decision (approve, scenario_id, rationale)
  API->>R: decide() validates state, role, rationale, feasible scenario
  R->>G: invoke(Command(resume=decision))
  G->>DB: manager_decisions + scenario_selections (atomic), report
  G-->>API: completed
```

- **The checkpointer is `langgraph-checkpoint-sqlite`** (`persistence/checkpointer.py`). The LangGraph `thread_id` is the `run_id`, so a run paused at approval or review resumes after a process restart. This is tested in `tests/integration/test_stack_smoke.py` (with `_resume_child.py`) and `tests/graph/test_restart_and_idempotency.py`.
- **Nodes are idempotent on re-execution.** IDs are deterministic (no random values), and `manager_approval` writes nothing before `interrupt()`. Repeated writes are no-ops, so a node that runs again after a crash or resume cannot duplicate records.
- **Resume requests are validated before the graph resumes** (`runner.decide` / `runner.review`):
  - the run must be paused for that kind of decision;
  - the actor must be an active Supply-Chain Manager;
  - the rationale must be at least 10 characters;
  - `approve` needs a scenario ID from the current attempt's feasible set;
  - review actions must be currently allowed.

  Anything else returns 4xx and leaves the run paused.

---

## 3. RAG: ingestion, retrieval and evidence

**Ingestion** (`cli.py ingest` → `services/ingestion_service.py`):
1. Validate the knowledge-pack manifest and checksums. The manifest records document ID, version, type, approval, effective, review and expiry dates, and section tags with conditions (for example, air freight only for high or critical severity).
2. Register the sources in `policy_sources` / `policy_sections` / `section_tags`.
3. Extract the PDF text with PyMuPDF (`services/pdf_text.py`), with text-PDF and integrity checks.
4. Chunk with a section-aware chunker (`services/chunker.py`): 700 characters, 80 overlap, within BRD §15 bounds. The current pack gives 15 chunks.
5. Embed with `all-MiniLM-L6-v2` (fixed, 384 dimensions, normalised).
6. Write a FAISS `IndexFlatIP` (`services/vector_index.py`) atomically, using the native format (no pickle) with a checksum.
7. Activate the index build (`index_builds`). It records which document versions it contains.

**Knowledge approval overlay** (`services/knowledge_governance.py`, `services/knowledge_approval.py`):
- Draft versions live in a separate pack, `backend/knowledge_drafts/` (manifest, PDF, checksums). The approved pack's manifest is never edited.
- The Domain Expert's decisions are stored per environment in `knowledge_approvals` (append-only). Ingestion and retrieval apply them over both manifests: an approved draft joins the index as an extra source and supersedes the earlier version; a retired version is withdrawn.
- **Approve** (under a lock): the draft's PDF checksum is verified, the effective date is the later of the planned date and today, the index is rebuilt, and the decision is recorded only after the new build is active. If the rebuild fails, nothing is applied.
- **Rules:** only the Domain Expert decides (route and trigger); whoever prepared a draft cannot approve it; one approve or reject per version; the only approved version of a document cannot be retired.
- An approval changes the index's source versions, so the knowledge fingerprint changes and evidence reviews stopped for a stale source can *Search documents again*. Running cases keep the evidence they retrieved.

**Retrieval** (`services/retrieval_service.py`):
- **Query plan:** one query per permission the case needs (alternate sourcing, standard freight, expedited air freight, on-hand stock, allowlist, spend control), plus a coverage query for any document type not otherwise queried. These queries are **predefined per tag**, not generated from free text.
- **Search:** the top 3 chunks by cosine score, restricted to the query's document type in the active index.
- **Validity check:** each hit's document is re-checked on the signal date: approved, latest version, effective, not expired, within its review date. Hits below a cosine score of 0.30 are kept but marked `below_threshold`.
- **Assessment:** a query is `evidenced` only if a usable hit carries its tag. Overall statuses: `evidenced`, `not_evidenced`, `insufficient_evidence`, `stale_source`, `index_outdated`, `retrieval_error`. Anything other than `evidenced` routes to manual review.
- **Persistence:** the evidence rows (`retrieved_evidence`, append-only) carry chunk ID, document, version, page, section, score and validity status.

**Citation restriction:** the scenario schema lists only this run's usable chunk IDs as allowed citation values (a per-run enum). After generation, `services/evidence_validator.py` checks every material claim:
- each action's sourcing and freight mode;
- on-hand stock use;
- assumptions and trade-offs (membership only).

A claim is backed only by a cited, usable passage carrying the required tag, under that tag's conditions (severity, supplier, mode). A failure makes the plan evidence-unsupported, and therefore infeasible.

**Document Q&A** (`services/document_qa_service.py`, `POST /knowledge/ask`):
- Retrieves the top 3 chunks from the approved index for the question and wraps them in an untrusted `<evidence>` block. The question is escaped inside `<question>`.
- Requires every statement to cite a usable chunk.
- Statuses: `Evidenced`, `Insufficient Evidence` (partial, or only invalid documents relevant) and `Not Evidenced` (no answer text).

---

## 4. Scenario generation: what the LLM does and does not do

`services/scenario_generator.py` and `models/llm_schemas.py`.

| The LLM provides | Python decides |
|---|---|
| A title, an on-hand quantity, and per action a supplier ID, quantity, logistics option ID and evidence references | Which supplier, freight and chunk IDs are **allowed** at all. The schema enums contain only approved suppliers with capacity and supporting evidence, freight modes with supporting evidence, and usable chunks |
| Assumptions, trade-offs, risk narrative (text) | Cost (purchase + freight), lead time, latest delivery, risk score (`services/scenario_calculator.py`) |
| | The four checks, evidence support, feasibility, distinctness, ranking, routing, selection |

- **Strict output:** strict JSON schema with `additionalProperties: false` and every property required. It is re-validated in Python (`models/llm_schemas.py`); anything invalid goes to manual review (`model_output_invalid`).
- **Pre-flight budget:** the prompt size is checked before the call. A prompt over 6,000 tokens is never sent (`context_budget_exceeded`). One bounded wait on a rate limit; then `rate_limited`.
- **Distinctness:** plans that are equivalent in substance count once (`services/scenario_identity.py`), so the "at least two" rule can't be met with duplicates.
- **The narrative text is display-only** and never used in checks, ranking or routing.

### Recovery Advisor (`services/recovery_search.py`, `services/recovery_advisor.py`)

An on-demand, advisory analysis for a run in manual review with reason `insufficient_feasible_scenarios`. It is **not a graph node**: the routing table, workflow state and allowed review actions are unchanged. Design: [`docs/design/recovery_advisor.md`](docs/design/recovery_advisor.md).

| Python computes (`recovery_search.py`) | The LLM provides (`recovery_advisor.py`) |
|---|---|
| The sources, using the same eligibility as generation (`ScenarioGenerator.allowed_options` on the run's stored retrieval outcome) | For each available option: a policy status (`permitted`, `requires_new_authorisation`, `not_permitted`, `not_addressed`) |
| Candidate plans: on-hand stock, then each supplier unused or with one freight option, filled cheapest first (exhaustive over supplier and freight choices) | A short explanation (≤ 400 characters) |
| The minimum spend limit, required-date shift, quantity, or date-and-limit change giving ≥ 2 distinct plans; each plan re-verified with `calculate` and `run_checks` on a hypothetical `CaseContext` copy | Citations, restricted by the schema to this run's usable chunk IDs |
| Diagnostic: plans that would pass only with a non-approved supplier | |

**Validation after the call** (one re-ask on failure, then `assessment_unavailable`):
- every available option is assessed exactly once;
- citations are usable chunks of the run, and every status except `not_addressed` cites at least one;
- **number guard:** each number in an explanation must appear in that option's facts, the case facts or the offered passages;
- **overrides:** a non-approved supplier is always `not_permitted`; a change to a notice-bound value (limit, date, quantity) is never `permitted` and is downgraded to `requires_new_authorisation`. The model's original status and the reason are stored.

Each analysis is one row in `recovery_analyses` (append-only). One analysis per review case every 2 minutes (429).

### Notice Reader (`services/notice_reader.py`, `POST /notices/read`)

Pre-fills the report form from a supplier's notice. **Read-only**: it creates no run, writes nothing, and the notice never enters the knowledge index (it is untrusted input, not approved knowledge). Design: [`docs/design/notice_reader.md`](docs/design/notice_reader.md).

| The LLM provides (strict schema) | Python verifies |
|---|---|
| Supplier and item (enums of master-data IDs), disruption type, remaining capacity, notice date, a severity suggestion (enum), each with the quote it was read from; a ≤ 300-character summary | The quote occurs in the notice (case and whitespace insensitive); the value follows from the quote (name or ID, item code, number or no-supply phrase, parsed date); summary numbers appear in the notice; values quoted from instruction-like text are rejected |

Required date, spend limit and case reference are never read from a notice; quantity comes from the inventory record. Invalid output gets one re-ask, then 502; provider errors 503; the manual form always remains.

---

## 5. The four feasibility checks (`services/constraint_service.py`)

All checks **fail closed**: missing or inconsistent data fails them.

| Check | Rule | Violation codes |
|---|---|---|
| `stock` | Requested supply ≥ demand; on-hand use ≤ stock above the reorder level; quantity per supplier ≤ capacity (aggregated per supplier); item matches | `SHORTFALL`, `ON_HAND_EXCEEDS_AVAILABLE`, `CAPACITY_EXCEEDED`, `ITEM_MISMATCH`, `MISSING_DATA` |
| `lead_time` | Each action's delivery date (signal date + supplier lead time + transit) ≤ required date | `LATE_DELIVERY`, `MISSING_DATA` |
| `spend_limit` | Total cost ≤ approved spend limit | `OVER_LIMIT`, `MISSING_DATA` |
| `supplier_allowlist` | Every supplier's allowlist status is `approved` | `NOT_ALLOWLISTED`, `MISSING_DATA` |

- **Feasibility:** a plan is feasible only if all four checks pass **and** it is evidence-supported (`models/domain.derive_validation_status`).
- **When a plan fails:** it stays stored as `infeasible` with its observed values, thresholds and violations, and can never be selected.
- **When fewer than two distinct plans are feasible:** NEXUS redrafts (with feedback on what failed) while the attempt budget lasts, then opens a manual review.
- **The same rules are enforced by the database** (see §7).

**Risk score:** the quantity-weighted mean of (supplier risk + logistics risk) ÷ 2, on a 1–5 scale; on-hand stock has no supply risk.

**Comparison** (`services/comparison_service.py`): 0.4 cost + 0.3 lead time + 0.3 risk, min-max normalised over the feasible plans; lower ranks first; ties broken by scenario ID.

---

## 6. Human decisions

| Where | Actions (Supply-Chain Manager only) | Effect |
|---|---|---|
| Manager approval | `approve` (one feasible scenario of the current attempt) | Selection and approval decision written atomically → report |
| | `reject` | → manual review `manager_rejected` |
| | `request_changes` | → redraft with the manager's comments while `attempt_in_budget < max_scenario_attempts`; else manual review `request_changes_budget_exhausted` |
| Manual review | `retry_retrieval` | Only for evidence reasons, and only if the approved documents changed since the case paused (knowledge fingerprint) |
| | `regenerate` | Fresh drafting budget; max 2 further-review retries |
| | `close` / `escalate` | Terminal; no plan selected, no report |
| | Record a consultation | `POST /runs/{id}/manual-review/consultations`: an active Domain Expert, notes, recorded by the manager. Advisory |
| | Request a recovery analysis | `POST /runs/{id}/recovery-analysis`: only for `insufficient_feasible_scenarios`. Advisory; not a decision, uses no retry (§4) |

- **Every decision stores** its kind, value, rationale (≥ 10 characters), actor, timestamp and interrupt ID.
- **Decisions are immutable** (§7).

---

## 7. Persistence and audit (`backend/db/migrations/`)

`app.db` holds 33 tables from five migrations, plus `schema_migrations` (maintained by the migration runner). The main groups:

- **Reference:** `users`, `suppliers`, `inventory_items`, `logistics_options`.
- **Knowledge:** `policy_sources`, `policy_sections`, `section_tags`, `index_builds`, `document_chunks`.
- **Runs:** `workflow_runs`, `disruptions`, `node_events`, `run_errors`, `case_reference_claims`.
- **Evidence:** `retrieved_evidence`, `evidence_assessments`.
- **Generation and validation:** `generation_budgets`, `generation_attempts`, `response_scenarios`, `scenario_actions`, `constraint_results`, `evidence_checks`, `scenario_evidence`, `comparisons`.
- **Decisions:** `manual_review_cases`, `review_consultations`, `recovery_analyses`, `manager_decisions`, `scenario_selections`, `reports`.
- **Governance:** `knowledge_approvals`, `admin_events`, `runtime_settings` (append-only; triggers enforce the role rules, consecutive settings versions, and that users are never deleted and at least one active Administrator remains).

```mermaid
erDiagram
  workflow_runs ||--|| disruptions : "one signal per run"
  workflow_runs ||--o{ node_events : records
  workflow_runs ||--o{ retrieved_evidence : retrieves
  workflow_runs ||--o{ response_scenarios : drafts
  response_scenarios ||--o{ constraint_results : "4 checks"
  response_scenarios ||--o{ evidence_checks : "per claim"
  workflow_runs ||--o{ comparisons : ranks
  workflow_runs ||--o{ manager_decisions : decides
  workflow_runs ||--o| scenario_selections : "approved plan"
  workflow_runs ||--o| reports : "after approval"
  workflow_runs ||--o{ manual_review_cases : reviews
  manual_review_cases ||--o{ review_consultations : consults
  manual_review_cases ||--o{ recovery_analyses : "advisory analyses"
  case_reference_claims }o--|| workflow_runs : "holds reference"
```

**Integrity decisions:**
- **STRICT tables with integrity rules:** CHECK constraints, foreign keys, and `json_valid` checks on JSON columns.
- **Append-only or immutable audit tables:** disruptions, run errors, evidence, assessments, budgets, attempts, scenarios, actions, check results, evidence checks, comparisons, decisions and review cases. Triggers raise on `UPDATE` / `DELETE`.
- **Workflow invariants in triggers.** Examples:
  - "feasible requires all four checks passed and supported evidence";
  - "a comparison may only rank feasible scenarios of the same attempt";
  - "approval requires a comparison of at least two feasible scenarios of the current attempt";
  - "a run with a selected scenario cannot enter manual review, closed or escalated";
  - `CHECK (instr(ranking_json, '"selected"') = 0)` (the comparison never selects).
- **Duplicate case-reference protection** (migration `0003_case_reference_claims.sql`):
  - **The rule:** a case reference may have at most one run that is `in_progress`, `awaiting_approval`, `manual_review` or `completed`.
  - **Atomic claim:** `RunRepository.create_run_claiming_case` checks for a blocking run, creates the run and claims the reference in one `BEGIN IMMEDIATE` transaction, so concurrent duplicates are serialised.
  - **Database guard:** triggers refuse inserting or moving a claim while a blocking run exists. This includes runs created before the migration, found through their `disruptions` row.
  - **Response:** a refused duplicate creates no run and returns **409 `duplicate_case_reference`** with the existing `run_id`.
  - **Retries:** the reference is free again once earlier runs are `failed`, `closed` or `escalated`.
- **Recovery analyses** (migration `0004_recovery_analyses.sql`): STRICT, `json_valid` on both JSON columns, immutable. A trigger accepts an insert only from an active Supply-Chain Manager, on an **open** review case with reason `insufficient_feasible_scenarios`, numbered consecutively per review case.
- **Configuration recorded per run:** each run stores its non-secret model and embedding configuration (`workflow_runs.config_json`, `llm_model`, `embedding_model`, `index_build_id`).
- **Connection model:** one connection per process in autocommit mode, with explicit `BEGIN IMMEDIATE` transactions and savepoints for nesting. WAL mode. A re-entrant lock serialises the shared connection across FastAPI worker threads (`persistence/database.py`).

---

## 8. API and frontend interaction

| Method and path | Roles | Purpose |
|---|---|---|
| `GET /health` | none | Liveness |
| `GET /identities` | none | Synthetic account directory (can be disabled) |
| `GET /me` | any active user | Resolve `X-User-Id` |
| `GET /ready` | Administrator | Component readiness and non-secret configuration |
| `GET /reference` | all roles | Master data for the submission form |
| `POST /cases` | Business User, Manager | Upload a signal (multipart field `file`); runs to the first pause. 201, 409 duplicate, 422 invalid |
| `GET /runs`, `GET /runs/{id}`, `GET /runs/{id}/history` | all roles | List (filters: `status`, `case_id`), detail (evidence, plans with checks, comparison, pending action), recorded history |
| `GET /runs/{id}/report` | all roles | Final report; 404 until approved |
| `POST /runs/{id}/decision` | Manager | approve / reject / request_changes |
| `POST /runs/{id}/manual-review` | Manager | retry_retrieval / regenerate / close / escalate |
| `POST /runs/{id}/manual-review/consultations` | Manager | Record a Domain Expert consultation |
| `POST /notices/read` | Business User, Manager | Notice Reader: verified form values with source quotes from a supplier notice (text PDF, `.txt` or pasted text). Read-only |
| `POST /runs/{id}/recovery-analysis` | Manager | Recovery Advisor analysis (201). 409 outside an open `insufficient_feasible_scenarios` review; 429 within 2 minutes of the last one |
| `GET /runs/{id}/recovery-analyses` | all roles | Stored analyses, newest first (also in `GET /runs/{id}/history` as `recovery_analyses`) |
| `GET /admin/users` · `POST /admin/users` · `PATCH /admin/users/{id}` | Administrator | List, add, change role or active state (reason required). Not on yourself; not the last active Administrator, nor the last active Manager while a case awaits a decision |
| `GET /admin/settings` · `PUT /admin/settings` · `GET /admin/settings/history` | Administrator | Five approved settings with allowed values; a change is a new version (new runs only) |
| `GET /admin/events` | Administrator, Compliance | Administration history (users, settings) |
| `GET /knowledge/drafts` · `GET /knowledge/drafts/{doc}/{v}/preview` | Domain Expert, Administrator, Compliance | Drafts awaiting approval and their extracted sections |
| `POST /knowledge/drafts/{doc}/{v}/approve` · `.../reject` · `POST /knowledge/sources/{doc}/{v}/retire` | Domain Expert | Decisions with reason; approve rebuilds the index |
| `GET /knowledge/decisions` | all roles | Recorded knowledge decisions |
| `GET /knowledge/sources` | all roles | Documents with validity for `as_of` |
| `GET /knowledge/chunks/{chunk_id}` | all roles | A cited passage with validity |
| `POST /knowledge/ask` | all roles | Grounded Q&A |

The frontend (`frontend/src`) talks only to these endpoints through the Vite dev proxy (`/api` → backend; `NEXUS_BACKEND_URL`):
- It sends `X-User-Id`.
- It polls run detail and history while a run is `in_progress`, to show the steps the backend records.
- It renders the backend's statuses, figures, checks and ranks without recomputing them.

Role workspaces live in `features/overview`. The case workspace (`features/workspace`) holds summary, plans, documents, progress, decision and report.

---

## 9. Security model

- **Identity is not authentication.**
  - **What it is:** `X-User-Id` must name an active user (else 401). `require_roles` enforces the role on each route (else 403).
  - **What it isn't:** there are no credentials, tokens or sessions. Any client that can reach the API can claim any seeded identity.
  - **Context:** acceptable for this local synthetic prototype (BRD decision A9). Not acceptable in production. In-app user and settings management makes this sharper: anyone who can reach the API can act as the Administrator. Every change is recorded with a reason; secrets and evidence settings are not editable.
- **Secrets:** `GROQ_API_KEY` is a `SecretStr` in `backend/.env` (gitignored). `public_dict()` excludes it; `/ready` reports only whether it is configured.
- **Input validation:** a capped upload read, a strict signal schema, and Pydantic request models (`extra="forbid"`). Errors return typed codes without stack traces.
- **Prompt injection:**
  - untrusted document and question text sits in delimited blocks, with system rules not to follow instructions inside them;
  - strict output schemas restrict IDs to allowed values;
  - routing and checks never read model or document text.

  There is a fixture test with an injection document. The model's robustness has not been adversarially evaluated.
- **Data access:** parameterised SQL in repositories. The FAISS index is loaded natively with checksum verification (no pickle).

---

## 10. Assumptions and limitations

- **Synthetic, small data:** one item, five suppliers, three logistics options, three documents (15 chunks), seeded users. Retrieval metrics from `backend/scripts/evaluate_retrieval.py` are measured on this self-authored pack and are not general accuracy claims.
- **Narrow model role by design:** with this data, the schema leaves the model a small choice (two approved alternate suppliers, three freight options, an on-hand quantity).
- **Single LLM provider (Groq)** with an account limit of about 8,000 tokens a minute. Under contention, drafting stops safely with `rate_limited` and the case goes to manual review.
- **SQLite and one process:**
  - one shared connection per process, with writes serialised;
  - WAL mode allows concurrent readers;
  - no horizontal scaling or multi-instance deployment;
  - no background workers. `POST /cases` runs the graph synchronously up to its first pause (typically 10–60 s; longer on the first call after a start, while the embedding model loads).
- **No authentication;** no user or configuration management UI. Users come from `backend/data/users.csv` (`cli.py seed-db`), configuration from `.env`.
- **Not implemented:** predictive ML, optimisation, multi-agent orchestration, ERP/WMS/TMS integration, monitoring, cloud deployment.
- **Frontend summaries are bounded** (20 recent case histories for dashboards, 40 for Activity History) because there is no aggregate endpoint.
