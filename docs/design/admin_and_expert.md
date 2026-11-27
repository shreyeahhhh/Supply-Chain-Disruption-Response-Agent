# Design: Administration and knowledge approval in the app

**Status:** implemented (see §9). **Date:** 27 Nov 2026. **Baseline:** BRD v1.3 §4 (stakeholders).

## 1. Why

Two BRD §4 duties are only partly in the product today:

| BRD §4 | Today | Gap |
|---|---|---|
| Administrator "manages users, configuration, and approved model settings" | Read-only System Health; users from a seed CSV; settings from `.env` | No in-app user or settings management |
| Domain Expert "approves reference knowledge, rules, and escalation criteria" | Approval recorded as manifest metadata, applied by the ingestion CLI | No in-app approval |

Both are governance features, so the design keeps to NEXUS's rules: least privilege, every change recorded with who, when and why, and nothing that changes a running case.

## 2. Administration (Administrator only)

### 2.1 Users

**Screen:** *System → Users*: a compact table (name, ID, role badge, active switch) and *Add user*.

| Action | Rules |
|---|---|
| Add a user | ID format as today; one of the five roles; starts active |
| Change role | Takes effect on the user's next request (identity is resolved on every request). Not on yourself |
| Deactivate / reactivate | Not yourself; never the last active Administrator; never the last active Supply-Chain Manager while a case awaits a decision |
| Delete | **Not offered.** Users are referenced by decisions and audit records, so they are deactivated, never deleted |

Every change needs a reason (≥ 10 characters) and is written to an append-only `admin_events` table (actor, action, target, before, after, reason, time). Recorded decisions keep the name of whoever made them.

### 2.2 Settings

**Screen:** *System → Settings*: the current values, each with its allowed range, and *Change* with a reason.

| Editable (approved model and workflow settings) | Not editable here, and why |
|---|---|
| Model, chosen from an **approved list** (configured in `.env`, for example `openai/gpt-oss-120b`) | API key: a secret; stays in `.env`, shown only as "configured" |
| Reasoning effort (low / medium / high) | Embedding model, chunk size and overlap: changing them changes the evidence and needs a re-index (BRD §15 fixes one embedding model) |
| Drafting attempts per round (1–3) | Retrieval top-k and similarity threshold: evidence policy, owned by the Domain Expert and code review |
| Further-review retries (0–3) | Ranking weights: part of the decision method; a change needs review outside the app |
| Model time budget (10–120 s) | |

**How a change applies:** stored in a versioned `runtime_settings` table; **new** runs read the latest version at start and record it in their configuration (as they already record config today). Running and paused cases keep the settings they started with. History shows every version with who and why.

## 3. Knowledge approval (Domain Expert)

### 3.1 The flow

```mermaid
flowchart LR
  P["Draft version registered<br/>(PDF + metadata in<br/>knowledge_drafts/)"] --> R["Domain Expert reviews<br/>text, sections, tags,<br/>dates"]
  R -->|Approve, with reason| A["Status approved →<br/>index rebuilt →<br/>new build active"]
  R -->|Reject, with reason| X["Stays out of the index"]
  A --> F["Knowledge fingerprint changes:<br/>evidence reviews can<br/>'Search documents again'"]
```

**Screen:** *Knowledge & Documents → Awaiting approval* (Domain Expert):
- Each draft shows document, version, type, effective and review dates, what it replaces, and its sections with permission tags.
- *Preview* opens the extracted text section by section (the same parser as ingestion), so the expert approves what NEXUS will actually index.
- *Approve* or *Reject*, each with a reason. *Retire* on an approved version withdraws it from evidence (with reason).

### 3.2 Rules

- **Only the Domain Expert approves.** Administrators can see drafts; they cannot approve.
- **Four eyes:** whoever registered a draft cannot approve it.
- **Approval re-indexes.** The existing ingestion service rebuilds the index from approved versions; the new build becomes active only if it succeeds. If it fails, the approval is not applied and the expert sees why.
- **Running cases are unaffected:** each run keeps the evidence it retrieved. Cases in further review for stale or missing evidence can then use *Search documents again* (already built: it is offered only when the knowledge fingerprint changes).
- Every decision is recorded in an append-only `knowledge_approvals` table.

### 3.3 Demo story (fits the existing data)

The procedure SOP-DISR-001 v1 shows *Stale: review overdue* on the Knowledge page. A renewed **v2** (same content, new review date) waits as a draft. The Domain Expert previews it and approves it; the index rebuilds; the stale warning clears; a case that was stopped for a stale source can now *Search documents again*. One minute, and it shows document governance end to end.

## 4. API

| Method and path | Role | Purpose |
|---|---|---|
| `GET /admin/users` · `POST /admin/users` · `PATCH /admin/users/{id}` | Administrator | List, add, change role or active state (reason required) |
| `GET /admin/settings` · `PUT /admin/settings` · `GET /admin/settings/history` | Administrator | Current values with ranges, change with reason, version history |
| `GET /knowledge/drafts` · `GET /knowledge/drafts/{doc}/{v}/preview` | Domain Expert, Administrator, Compliance Reviewer | Drafts awaiting approval and their extracted sections |
| `POST /knowledge/drafts/{doc}/{v}/approve` · `.../reject` · `POST /knowledge/sources/{doc}/{v}/retire` | Domain Expert | Decisions with reason; approve rebuilds the index |
| `GET /admin/events` | Administrator, Compliance Reviewer | The administration and approval history |

Migration `0005` adds `admin_events`, `runtime_settings` and `knowledge_approvals` (append-only, STRICT, with triggers for the rules above, such as "not the last active Administrator").

## 5. Safety and honesty

- **The big caveat:** identity is still identification, not authentication. With in-app user management, anyone who can reach the API can claim the Administrator ID. This is acceptable for a local, synthetic demo only if stated plainly, and it is decision 1 below.
- Secrets are never editable or shown. Evidence-shaping parameters are not editable in the app.
- Nothing changes a running or paused case.

## 6. Tests (outline)

Role checks for every endpoint; self-protection and last-administrator rules (API and trigger); settings ranges and the approved-model list; new runs record the new settings while a paused run keeps its own; four-eyes rule; approve → new index build and fingerprint change → *Search documents again* becomes available on a stale-source review; failed re-index leaves the old build active; reject and retire; append-only triggers; frontend screens and permissions.

## 7. Effort

About 3–4 days in total: administration (users and settings) 1.5 days; knowledge approval 1.5–2 days (the re-index path and its failure handling need care); documentation and Postman 0.5 day.

## 8. Decisions for you

1. **Authentication:** keep identification-only and state the limitation (recommended for the competition), or add a password sign-in first (about 1 more day, and every account then needs a password)?
2. **Settings scope:** the five settings in §2.2 (recommended), or also retrieval threshold and top-k (changes evidence; I'd keep them out)?
3. **Knowledge drafts:** approve, reject and retire drafts registered on disk with their metadata (recommended), or a full in-app upload with section and permission-tag authoring (much larger)?
4. **Order:** build knowledge approval first (stronger demo story with the stale SOP), then administration (recommended), or administration first?

## 9. As built

**Decisions taken:** identification only, stated plainly; the five settings in §2.2; drafts registered on disk; knowledge approval built first.

**Changes from the design:**
- Drafts live in their own pack, `backend/knowledge_drafts/`, and decisions are stored per environment in `knowledge_approvals`. Ingestion and retrieval apply them as an overlay, so an approval in one environment never edits the repository's manifest or affects another environment.
- The effective date of an approval is the later of the planned date and the approval date.
- Compliance Reviewers can also see drafts and the administration history (read-only).
- A Domain Expert can retire a version only when another approved version of the document exists.

**Verified:**
- Backend: 930 tests (11 new governance tests: approve and supersede, the stale-source case that can *Search documents again* after approval, four eyes, reject and retire, failed rebuild applies nothing, users, self-protection, last Administrator and Manager, settings for new runs only and after restart, append-only tables); integration 37.
- Frontend: 168 tests (5 new) and build.
- Postman folder 10 (9 requests).
- Live on a scratch environment: the Domain Expert approved SOP-DISR-001 v2 in 19 s; v2 became the current version (usable evidence) and v1 superseded, on a new index build.

**Don't approve the draft in the walkthrough environment before presenting:** it changes the knowledge fingerprint, so WALK-102 would offer *Search documents again* instead of the scripted *Draft new plans*.
