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

## A3. `GET /reference` (Stage 4): master data for the New Disruption form and the case workspace

**Gap.** The New Disruption form must offer the affected supplier and item from the master data, so a user cannot type an unknown id that Signal Intake would reject. The workspace must also show supplier and logistics context. No endpoint exposes master data today.

**Contract.**
- A new endpoint for any active role. It returns `{suppliers: [...], inventory_items: [...], logistics_options: [...]}` exactly as stored in SQLite (imported by T8): supplier id, name, allowlist status, lead time, capacity, unit price in cents, risk rating and contract reference; item stock, reorder level and demand; option route, mode, cost in cents, transit days and risk rating.
- Read-only, nothing computed. No other endpoint changes.

**Regression protection.**
- New tests: 200 for every role, 401 without an identity, the content equals the seeded master data, and nothing is written.
- The route inventory test is extended by exactly this path.

## A5. `supplier_context` in `GET /runs/{id}` (Stage 4)

**Gap.** The workspace's Case overview must show the supplier, inventory and logistics context that the Supplier Context node assembled for this run, including the affected supplier's remaining capacity from the signal (A14) and the available on-hand stock (A11). It is already in graph state but not exposed.

**Contract.**
- `RunDetail` gains one optional field, `supplier_context` (an object or `null`), copied from graph state. It is `null` for a run rejected before Supplier Context.
- No other field changes. Values are the node's stored output, nothing recomputed.

**Regression protection.**
- New tests: present for an official case and equal to the stored state; `null` for an intake rejection.
- The existing run-detail tests still pass unchanged.

## A6. `GET /knowledge/chunks/{chunk_id}` (Stage 4): cited passage for the evidence viewer

**Gap.** Evidence lists and Q&A citations carry chunk ids and metadata but not the passage text. The evidence viewer must show the actual cited passage, with document, version, section, page and validity, and must never fabricate missing information.

**Contract.**
- A new endpoint for any active role, with an optional `as_of` (date, default today). It returns:
  - from the stored chunk: `chunk_id`, `doc_id`, `version`, `doc_name`, `doc_type`, `approval_status`, `page`, `section_id`, `text`, `index_build_id`, `char_start` and `char_end`;
  - `tags` with their scopes (from `chunk_tags`);
  - `section_heading` (from the approved manifest; `null` if not listed there);
  - `validity` on `as_of` (the same T5 `document_validity` rule as `GET /knowledge/sources`);
  - `in_active_index`.
- Unknown chunk id gives 404. Read-only. The passage text is the indexed text, unmodified.

**Regression protection.**
- New tests: a cited chunk from a real run returns the indexed text and metadata; validity changes with `as_of` (the SOP is stale on 2027-04-05); 404 for an unknown id; 401 without an identity; nothing is written.
- The route inventory is extended by exactly this path.

## Not planned

- `GET /activity`. Per refinement 3, the activity feed is built from existing run histories.
