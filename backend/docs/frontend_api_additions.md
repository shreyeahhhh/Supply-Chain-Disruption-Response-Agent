# Additive, read-only API changes for the NEXUS frontend

Every change is recorded here **before** it is implemented, as required by the frontend brief (refinement 7). Each entry gives the gap it closes, the contract it affects, and how regression tests protect the completed T0–T10 functionality.

Rules that apply to all entries:
- additive only;
- read-only (no writes, no workflow effect);
- no existing field, status code or behaviour changes;
- all existing T0–T10 suites must still pass.

---

## A1. `GET /me` (Stage 2)

**Gap.** The login screen and header must confirm which user the frontend is acting as, and with which role. Today the only way is to call some other endpoint and infer the role from 200 or 403, which is unreliable and confusing.

**Contract.** A new endpoint. It returns `{user_id, display_name, role, active}` for the validated `X-User-Id`, using the existing `current_user` dependency: 401 for a missing, malformed, unknown or inactive id. Any active role may call it. No other endpoint changes.

**Regression protection.**
- New tests: 200 for each role; 401 for missing, unknown, inactive or malformed ids; no secret in the body.
- The T10 route-inventory test is extended **by exactly the new paths**. The existing expected set is otherwise unchanged, so any other new route still fails the test.
- The full offline and integration suites are re-run.

## A2. `GET /identities` (Stage 2): demo identity directory

**Gap.** The unified login screen lets the user **select** a seeded demo user (brief §3). There is no endpoint that lists users, and the login screen has no identity yet, so this endpoint cannot require `X-User-Id`.

**Contract.**
- A new endpoint that needs no identity. It returns `{"notice": …, "identities": [{user_id, display_name, role}]}` for **active** users only (no inactive users, no other fields).
- It is controlled by a new setting, `DEMO_IDENTITY_DIRECTORY` (default `true` for local demonstration). When it is `false` the endpoint returns 404, and the login screen falls back to typing a user id, which is then verified with `/me`.
- The response includes the notice: "Demonstration identification only. This is not authentication: anyone with access to this environment can select any identity."

**Security note (decision A9 unchanged).** Listing ids adds no real exposure beyond the existing mechanism, because knowing an id is already all that `X-User-Id` requires. The setting lets a deployment hide the directory, but real authentication is still required for production.

**Regression protection.**
- New tests: lists only active users with exactly the three fields; 404 when disabled; the inactive manager is excluded; no secret appears.
- Settings tests: the new setting defaults to `true` and parses `false`.
- The route inventory is extended as in A1.
- Full suites re-run.

---

## A4. Case fields and `offset` on `GET /runs` (Overview redesign)

**Gap.** The Overview's exception queue, severity breakdown, supplier and severity filters and the critical-disruption highlight need each run's severity, affected supplier and item, and required-by date. `GET /runs` returns only run identity and status. Without this, the frontend would have to call `GET /runs/{id}` once per run just to fill a table row, and that call also triggers graph-state reads and manual-review action recomputation.

**Contract.**
- `RunSummary` gains **optional** fields read from the stored, validated disruption (the `disruptions` table, written by Signal Intake): `severity`, `disruption_type`, `affected_supplier_id`, `affected_supplier_name`, `affected_item_id`, `affected_item_description`, `signal_date`, `required_by_date`, `required_demand_units`.
  - A run whose signal was rejected at intake has no disruption, so these fields are `null`.
  - The supplier name and item description come from master data (`suppliers`, `inventory_items`) and are `null` if the record is missing.
- `GET /runs` accepts `offset` (0–800, default 0) for pagination.
- Existing fields, their order and meaning, the defaults (`limit` 50, at most 200), the filters and the status codes are unchanged. No values are computed: everything is copied from stored records.
- The response stays read-only. `RunDetail` extends `RunSummary`, so it gains the same optional fields; no other `RunDetail` field changes.

**Regression protection.**
- New tests:
  - the official cases' fields match their signal files;
  - a run rejected at intake has `null` case fields;
  - `offset` pages correctly without overlap, and an offset over 800 gets 422;
  - the old fields are unchanged.
- The full T10 API suite (which asserts existing response fields) and all offline and integration suites are re-run.

---

## Planned for later stages (documented in full before implementation)

- **A3 `GET /reference`** (Stage 4): suppliers, items and logistics options for the New Disruption form.
- **A5 `supplier_context` in `GET /runs/{id}`** (Stage 4): already in graph state; currently not exposed.
- **A6 `GET /knowledge/chunks/{chunk_id}`** (Stage 4): cited passage text and metadata for the evidence viewer.
- **Not planned:** `GET /activity`. Per refinement 3, the activity feed is built from existing run histories.
