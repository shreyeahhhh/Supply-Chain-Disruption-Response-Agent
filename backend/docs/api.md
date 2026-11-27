# Backend HTTP API (T10)

> **Scope:** this is the API as delivered in T10. Endpoints added since then are listed with their roles in [ARCHITECTURE.md §8](../../ARCHITECTURE.md#8-api-and-frontend-interaction): `/me`, `/identities`, `/reference`, `/knowledge/chunks/{chunk_id}` (see [frontend_api_additions.md](frontend_api_additions.md)), `/notices/read`, `/runs/{id}/recovery-analysis(es)`, `/admin/*`, `/knowledge/drafts/*`, `/knowledge/sources/{doc}/{v}/retire` and `/knowledge/decisions`. The interactive schema below always reflects the running code.

Base URL (local): `http://localhost:8000`. Interactive schema: `/docs` (Swagger UI) and `/openapi.json`.

Start the backend from `backend/`:

```
python cli.py seed-db
python cli.py ingest
uvicorn main:app --port 8000
```

## Identity and roles

Every endpoint except `GET /health` requires the header `X-User-Id: <user id>`.

- The id is checked against the `users` table on **every request**. A missing, malformed, unknown or inactive id gets `401 unauthenticated`.
- Authorization uses the role **stored in the database**; any role sent by the client is ignored. A role that isn't permitted gets `403 forbidden`.
- **Limitation (decision A9):** this identifies the caller but does not authenticate them. Anyone who knows a valid id can use it. It is a local demonstration mechanism; production needs real authentication (for example OIDC or signed tokens) in front of it, and the role checks stay as they are.

| Endpoint | business_user | supply_chain_manager | domain_expert | administrator | compliance_reviewer |
|---|---|---|---|---|---|
| `GET /health` | open (no header) | | | | |
| `GET /ready` | | | | ✓ | |
| `POST /cases` | ✓ | ✓ | | | |
| `GET /runs`, `/runs/{id}`, `/runs/{id}/history`, `/runs/{id}/report` | ✓ | ✓ | ✓ | ✓ | ✓ |
| `POST /runs/{id}/decision` | | ✓ | | | |
| `POST /runs/{id}/manual-review` | | ✓ | | | |
| `POST /runs/{id}/manual-review/consultations` | | ✓ | | | |
| `GET /knowledge/sources`, `POST /knowledge/ask` | ✓ | ✓ | ✓ | ✓ | ✓ |

## Error responses

Every error has the same JSON shape:

```json
{"error_code": "conflict", "message": "only a feasible scenario of this run's current attempt can be approved"}
```

The optional fields are `details` (a list; for validation errors, each entry is `{location, message}`) and `run_id` (present when a run was created but its upload was rejected).

- Input values are never echoed back.
- Stack traces, exception class names, file paths, SQL and secrets never appear; unexpected failures return `500 {"error_code": "internal_error", "message": "an internal error occurred"}` and are logged server-side.

| Status | error_code | When |
|---|---|---|
| 401 | `unauthenticated` | missing, malformed, unknown or inactive `X-User-Id` |
| 403 | `forbidden` | the role is not permitted |
| 404 | `not_found`, `report_not_available` | unknown run; report requested before the run completed |
| 409 | `conflict` | wrong pause kind, resolved pause or duplicate submission, scenario not approvable, review action not currently allowed |
| 422 | `validation_error`, `invalid_input` | invalid body; signal rejected by Signal Intake (with `run_id`) |
| 429 | `llm_rate_limited` | Q&A only; includes a `Retry-After` header |
| 502 | `model_output_invalid` | Q&A only: the model's answer failed citation validation twice |
| 503 | `llm_unavailable`, `retrieval_unavailable`, `context_budget_exceeded` | Q&A only |

## Workflow endpoints

All writes go through `graph/runner.py`, so they pass through graph routing, re-validation in the node after resume, and the database triggers. No endpoint writes scenarios, decisions, selections or reports directly. Requests that resume the same run are serialised; when the same decision is submitted twice concurrently, exactly one succeeds and the other gets `409`.

### `POST /cases`

Multipart upload of one file in the form field `file`: a `.json` file with content type `application/json`, at most 64 KB (the read is capped). The workflow runs until its first pause (manager approval or manual review) or its end.

```
curl -X POST localhost:8000/cases -H "X-User-Id: U-BIZ-01" -F "file=@data/cases/DEMO-001_normal.json;type=application/json"
```

`201`:

```json
{"run_id": "170e2a0c-…", "status": "awaiting_approval", "case_id": "DEMO-001", "current_node": "manager_approval",
 "pending_action": {"kind": "manager_approval", "allowed_actions": ["approve", "reject", "request_changes"],
                    "budget_seq": 1, "attempt_in_budget": 1,
                    "feasible_scenario_ids": ["170e2a0c-…:b1:a1:s0", "170e2a0c-…:b1:a1:s1"]}}
```

If the signal is rejected (wrong type, too large, not UTF-8, malformed JSON, schema violation, unknown supplier or item), the run is recorded as `failed` and the response is `422`:

```json
{"error_code": "invalid_input", "message": "the signal file must be a .json file",
 "details": [{"code": "INVALID_FILE_TYPE", "field": null}], "run_id": "…"}
```

A run that pauses for manual review is still `201`, with `pending_action.kind = "manual_review"`.

### `GET /runs?status=&case_id=&limit=`

Lists recent runs as summaries: `run_id`, `case_id`, `status`, `current_node`, `submitted_by`, timestamps. A disruption (`case_id`) may have several runs.

### `GET /runs/{run_id}`

Returns the run in full:

- status, current node and counters;
- the validated case and the Supplier Context `data_flags`;
- evidence: retrieval round, overall and per-query assessment, retrieved chunks with document, version, page, section, score and validity;
- the current attempt's scenarios with Python-computed figures, their four `checks` and `evidence_checks`;
- `feasible_scenario_ids` and the deterministic `comparison` (ranking and rationale; it never selects);
- `pending_action`: for manual review, `allowed_actions` is **recomputed now**, so a knowledge correction made during the pause is reflected;
- `selected_scenario_id` (set only after an approval), `manual_review`, `error`, `report_available` and the non-secret `config`.

### `GET /runs/{run_id}/history`

Returns node events (with LangGraph step), errors, generation budgets and attempts (trigger, outcome, token and latency metrics, rate-limit headers), decisions, review cases and Domain Expert consultations.

### `GET /runs/{run_id}/report`

Returns `200` only when the run is `completed`, which is possible only after a manager approval. Otherwise `404 report_not_available`. The body holds the selected scenario, its figures and cost breakdown, the four check results, per-action citations, the comparison, the decision (approver, rationale, timestamp), the node history and the model configuration.

### `POST /runs/{run_id}/decision` (supply_chain_manager)

```json
{"decision": "approve", "scenario_id": "<feasible id of the current attempt>", "rationale": "at least 10 characters"}
{"decision": "reject", "rationale": "…"}
{"decision": "request_changes", "rationale": "comments are passed to the next generation attempt"}
```

- **approve** → Reporting → `completed`.
- **reject** → manual review (`manager_rejected`).
- **request_changes** → regenerates while the attempt budget lasts, then manual review (`request_changes_budget_exhausted`).
- `409` for an infeasible scenario, a scenario from another run or a previous attempt, a run that isn't awaiting approval, or a repeat submission.
- `422` for a missing scenario on approve, a scenario sent with reject or request changes, a short rationale, or unknown fields such as a free-text `action`.

Returns the updated run, in the same shape as `GET /runs/{id}`.

### `POST /runs/{run_id}/manual-review` (supply_chain_manager)

```json
{"action": "retry_retrieval" | "regenerate" | "close" | "escalate", "rationale": "…"}
```

The action must be in the **currently allowed** set (review policy, plan §10); otherwise `409`.

- `regenerate` is never offered for evidence problems.
- `retry_retrieval` for an evidence problem needs an approved, re-indexed correction that fixes it.
- After `MAX_MANUAL_REVIEW_RETRIES`, only `close` and `escalate` remain.
- `close` and `escalate` are terminal: no selection and no report.

### `POST /runs/{run_id}/manual-review/consultations` (supply_chain_manager)

```json
{"consulted_user_id": "U-EXP-01", "notes": "at least 10 characters"}
```

Records a Domain Expert consultation on the open review case. It is advisory; the manager still decides. An identical repeat succeeds without adding a row. Different notes for the same expert and case get `409`. A consulted user who isn't an active domain expert gets `422`. No open case gets `409`.

## Knowledge endpoints (read-only, separate from the workflow)

### `GET /knowledge/sources?approval_status=&as_of=`

Lists each registered document version: `doc_id`, `version`, `name`, `doc_type`, `approval_status`, `approved_by`, effective, review and expiry dates. It also gives `validity` on `as_of` (default today): `usable`, `superseded`, `stale_review_expired`, `expired`, `not_yet_effective` or `unapproved`. `indexed` says whether the version is in the active index build. The active index build is described separately.

### `POST /knowledge/ask`

```json
{"question": "When may expedited air freight be used during a supply disruption?", "as_of": "2026-12-01"}
```

`as_of` is optional and defaults to today (UTC). The question must be 3–500 characters.

`200`:

```json
{"question": "…", "status": "Evidenced",
 "answer": "Expedited air freight may be used for disruptions classified high or critical.",
 "statements": [{"text": "…", "citations": ["IB-…:SOP-DISR-001:v1:s5:c0"]}],
 "citations": [{"chunk_id": "IB-…:SOP-DISR-001:v1:s5:c0", "doc_id": "SOP-DISR-001",
                "doc_name": "Supply Disruption Response Procedure (synthetic)", "version": 1, "doc_type": "sop",
                "page": 5, "section_id": "s5", "score": 0.61, "approval_status": "approved", "evidence_status": "usable"}],
 "excluded_sources": [], "reason": null, "as_of": "2026-12-01", "index_build_id": "IB-…",
 "model": "openai/gpt-oss-120b", "llm_called": true, "usage": {"prompt_tokens": 1353, "completion_tokens": 111}}
```

`status` is one of:

- **`Evidenced`**: every statement cites at least one retrieved chunk that is usable approved evidence.
- **`Insufficient Evidence`**: either the documents support only part of the answer (only the supported statements are returned), or relevant passages exist but come from documents that aren't currently valid (listed in `excluded_sources`), or the index is out of date.
- **`Not Evidenced`**: no approved, current passage addresses the question. `answer` is `null`.

How an answer is produced:

1. Retrieval is T5's: one top-3 query per document type, approved chunks of the active build only, with T5 validity for `as_of`. Nothing is persisted.
2. The model (Groq, strict JSON Schema) sees only usable chunks, as escaped untrusted `<evidence>` blocks; the question is escaped inside `<question>`.
3. Citations are restricted by the schema to the offered chunk ids and re-checked afterwards.
4. An answer with any uncited statement or unknown id is rejected. After one re-ask the response is `502`; nothing unverified is ever returned.

## Observability

- `GET /health`: liveness, no identity required.
- `GET /ready` (administrator): database (WAL, foreign keys, schema version), checkpointer, Groq key configured (never its value), embedding model and active vector index.
