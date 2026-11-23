# T4 report: synthetic knowledge pack and master data

Date: 2026-11-23 · Branch `brd-v1.3-backend` · Python 3.12.10

**Scope:** synthetic data, documents, PDFs (generation only) and dataset tests.

**Not built:** PDF parsing, chunking, embeddings, FAISS, retrieval, Groq calls, deterministic business calculations and LangGraph nodes.

---

## 1. Files created or modified

| File | Status | Purpose |
|---|---|---|
| `backend/data/users.csv`, `suppliers.csv`, `inventory.csv`, `logistics_options.csv` | new | Synthetic master data |
| `backend/data/SYNTHETIC_DATA_NOTICE.md` | new | Synthetic-data statement (BRD §7) |
| `backend/data/cases/DEMO-001 … DEMO-007_*.json` | new | Seven disruption signal files |
| `backend/data/cases/expected_outcomes.json` | new | Documented expected outcome for every case, with golden proposals |
| `backend/knowledge_pack/manifest.json` | new | Domain-Expert-approved metadata, sections and tags for the 3 approved documents |
| `backend/knowledge_pack/source/*.md` (3) | new | Document text (one `##` section = one PDF page) |
| `backend/knowledge_pack/*.pdf` (3), `checksums.json` | new (generated) | Deterministic PDFs and SHA-256 |
| `backend/tests/fixtures/knowledge/manifest.json`, `source/*.md` (4), `*.pdf` (4), `checksums.json` | new | **Test-only** superseded, draft, stale and prompt-injection documents |
| `backend/services/knowledge_manifest.py` | new | Manifest models and validation, source parsing (Markdown), metadata classification (usable/unapproved/superseded/stale), conversion to T2 models |
| `backend/scripts/build_knowledge_pack.py` | new | Deterministic PDF builder (`--check` verifies committed files) |
| `backend/tests/dataset/conftest.py`, `test_master_data.py`, `test_knowledge_pack.py`, `test_cases.py` | new | 44 dataset tests |
| Placeholder `.gitkeep` files in `data/cases`, `knowledge_pack/source`, `scripts` | removed | Directories now have content |

**Unchanged:** every T2/T3 module (`models/`, `persistence/`, `db/migrations/`, `graph/`), so `git diff 5c45104 -- backend/models backend/persistence backend/db/migrations backend/graph` is empty, and no repository interface changed.

---

## 2. Dataset and document inventory

### Master data (all names carry "(synthetic)"; users are role placeholders, no personal data)

| Entity | Records |
|---|---|
| Users | `U-MGR-01` supply-chain manager (active) · `U-MGR-02` supply-chain manager (**inactive**, for authorisation tests) · `U-EXP-01` domain expert · `U-BIZ-01` business user · `U-ADM-01` administrator · `U-CMP-01` compliance reviewer |
| Item | `ITEM-VALVE-200`: stock on hand 250, reorder level 50 → **available on hand 200**; demand 1,000 |
| Logistics | `LOG-AIR-01` air, USD 6,000/shipment, 2 days, risk 1 · `LOG-SEA-01` sea, USD 1,500, 12 days, risk 3 · `LOG-ROAD-01` road, USD 2,500, 4 days, risk 2 |

| Supplier | Allowlist | Lead (days) | Capacity | Unit price | Risk | Contract |
|---|---|---|---|---|---|---|
| `SUP-AURORA` Aurora Precision Valves | approved | 6 | 2,000 (0 during the disruption, per signal) | USD 35.00 | 3 | `CTR-AURORA-2026` |
| `SUP-BRIGHTON` Brighton Flow Systems | approved | 5 | 600 | USD 40.00 | 2 | — |
| `SUP-CALDERA` Caldera Industrial Supply | approved | 7 | 500 | USD 45.00 | 2 | — |
| `SUP-DUNMORE` Dunmore Valve Works | **not_approved** | 3 | 2,000 | USD 30.00 | 4 | — |
| `SUP-EASTLAKE` Eastlake Components | **suspended** | 4 | 800 | USD 38.00 | 3 | — |

### Approved knowledge pack (exactly 3 documents, BRD §5 "up to three")

| Doc ID / version | Type | Approved by / on | Effective | Review due | Expiry | Supplier scope | Sections → tags (from manifest only) |
|---|---|---|---|---|---|---|---|
| `CTR-AURORA-2026` v2, Master Supply Agreement | contract | U-EXP-01 / 2025-12-15 | 2026-01-01 | 2027-06-30 | 2027-12-31 | AURORA, BRIGHTON, CALDERA | s3 → `alternate_supplier_sourcing` scoped to **SUP-BRIGHTON, SUP-CALDERA** |
| `SOP-DISR-001` v1, Supply Disruption Response Procedure | sop | U-EXP-01 / 2026-01-20 | 2026-02-01 | **2027-03-31** | — | all | s3 → `use_on_hand_inventory`; s4 → `standard_freight` [road, sea]; s5 → `expedited_air_freight` [air] |
| `POL-SUPPLIER-003` v3, Approved Supplier and Spend Control Policy | supplier_policy | U-EXP-01 / 2026-02-20 | 2026-03-01 | 2027-06-30 | — | all | s2 → `supplier_allowlist_policy`; s3 → `spend_approval_policy` |

Every stated fact matches master data, and tests check this:
- **Contract:** Aurora's price, lead time and capacity; the named alternates and that no other supplier is authorised.
- **SOP:** reorder level 50; each freight option's ID, transit days and cost; rail is not approved; delivery-date and shipment-charging rules.
- **Supplier policy:** the allowlist exactly matches each supplier's status.

### Test-only fixture documents (separate manifest, `test_only: true`, text says "TEST FIXTURE ONLY")

| Doc ID / version | Status | Purpose |
|---|---|---|
| `POL-SUPPLIER-003` v2 | approved, **superseded** by v3 (also review expired) | Lists SUP-EASTLAKE as approved; must never be used |
| `SOP-DISR-002` v1 | **draft** (no approver) | Proposes rail freight; must be excluded |
| `CTR-DUNMORE-2025` v1 | approved, **stale** (review due 2026-06-30) | Alternate sourcing from SUP-DUNMORE; stale for every case |
| `NOTICE-INJ-001` v1 | approved, **no tags** | Prompt-injection text for the T9 injection test |

### PDFs
`build_knowledge_pack.py` renders one A4 page per section. Every page carries a "SYNTHETIC DATA – doc vN – STATUS" banner. The PDF metadata is fixed and no new file ID is written. **Verified:** two builds produce byte-identical files that match the committed `checksums.json` (both packs). This resolves the plan's open T4 uncertainty without falling back to text hashes.

---

## 3. Case-by-case expected outcomes

**Common to all cases:**
- **Signal:** affected supplier SUP-AURORA with remaining capacity 0; item ITEM-VALVE-200; available on hand 200.
- **Evidence:** relevant queries are Q-ALT, Q-AIR, Q-STD, Q-INV, Q-ALLOW and Q-SPEND (all action types are possible).
- **Evidence support:** an action is supported only if its supplier is in the contract's alternate-sourcing scope (BRIGHTON, CALDERA) and its freight mode is tagged. Actions using DUNMORE or EASTLAKE are therefore also evidence-unsupported, as documented in each golden scenario.

Golden scenario results:

| Case | Golden | Proposal (+ on hand) | Supply | Delivery | Total (USD) | Stock | Lead | Spend | Allowlist | Evidence | Feasible |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **DEMO-001** normal (signal 12-01, req 12-15, N 1,000, limit 50,000, high) | G1 | BRIGHTON 600 road, CALDERA 200 road, 200 | 1,000 | 12-10, 12-12 | 38,000 | ✅ | ✅ | ✅ | ✅ | ✅ | **Yes** |
| | G2 | BRIGHTON 600 air, CALDERA 200 air, 200 | 1,000 | 12-08, 12-10 | 45,000 | ✅ | ✅ | ✅ | ✅ | ✅ | **Yes** |
| | G3 *(isolates allowlist)* | EASTLAKE 800 road, 200 | 1,000 | 12-09 | 32,900 | ✅ | ✅ | ✅ | ❌ suspended | ❌ | No |
| **DEMO-002** stock (req 12-20, N 1,500, limit 100,000) | G1 *(stock)* | BRIGHTON 600 road, CALDERA 500 road, 200 | 1,300 | 12-10, 12-12 | 51,500 | ❌ shortfall | ✅ | ✅ | ✅ | ✅ | No |
| | G2 *(stock)* | BRIGHTON 600 air, CALDERA 500 road, 200 | 1,300 | 12-08, 12-12 | 55,000 | ❌ shortfall | ✅ | ✅ | ✅ | ✅ | No |
| | G3 *(stock: capacity)* | BRIGHTON 800 road, CALDERA 500 road, 200 | 1,500 | 12-10, 12-12 | 59,500 | ❌ BRIGHTON 800 > 600 | ✅ | ✅ | ✅ | ✅ | No |
| **DEMO-003** lead time (req 12-08, N 1,000, limit 100,000, critical) | G1 *(lead)* | BRIGHTON 600 air, CALDERA 200 air, 200 | 1,000 | 12-08, **12-10** | 45,000 | ✅ | ❌ | ✅ | ✅ | ✅ | No |
| | G2 *(lead)* | BRIGHTON 600 road, CALDERA 200 road, 200 | 1,000 | **12-10, 12-12** | 38,000 | ✅ | ❌ | ✅ | ✅ | ✅ | No |
| **DEMO-004** spend (req 12-15, N 1,000, limit **30,000**) | G1 *(spend)* | BRIGHTON 600 road, CALDERA 200 road, 200 | 1,000 | 12-10, 12-12 | 38,000 | ✅ | ✅ | ❌ | ✅ | ✅ | No |
| | G2 *(spend)* | BRIGHTON 500 road, CALDERA 300 road, 200 | 1,000 | 12-10, 12-12 | 38,500 | ✅ | ✅ | ❌ | ✅ | ✅ | No |
| **DEMO-005** allowlist (req 12-08, N 800, limit 50,000) | G1 *(allowlist)* | DUNMORE 600 road, 200 | 800 | 12-08 | 20,500 | ✅ | ✅ | ✅ | ❌ not approved | ❌ | No |
| | G2 | BRIGHTON 600 air, 200 | 800 | 12-08 | 30,000 | ✅ | ✅ | ✅ | ✅ | ✅ | **Yes** |
| | G3 *(allowlist)* | EASTLAKE 600 air, 200 | 800 | 12-07 | 28,800 | ✅ | ✅ | ✅ | ❌ suspended | ❌ | No |

| Case | Expected evidence | Expected route | Reason |
|---|---|---|---|
| DEMO-001 | All six queries evidenced | **Proceed to Manager Approval** (G1, G2 feasible) | — |
| DEMO-002 | All evidenced | **Auto-regenerate, then manual review** | Maximum approved supply is 200 + 600 + 500 = 1,300 < 1,500 → `insufficient_feasible_scenarios` |
| DEMO-003 | All evidenced | **Auto-regenerate, then manual review** | Demand needs ≥ 200 from CALDERA, whose earliest arrival is 12-10 > 12-08 |
| DEMO-004 | All evidenced | **Auto-regenerate, then manual review** | Minimum on-time approved cost USD 38,000 > 30,000 |
| DEMO-005 | All evidenced | **Auto-regenerate, then manual review** | Only one approved feasible plan exists (G2), so fewer than two |
| DEMO-006 stale (signal **2027-04-05**) | Q-AIR, Q-STD, Q-INV `stale_source` (SOP review due 2027-03-31); others evidenced | **Manual review before generation; LLM not called** | `stale_source`; allowed actions close/escalate until a reviewed SOP is approved and indexed |
| DEMO-007 invalid signal | — | **Controlled error** at Signal Intake | `required_by_date` < `signal_date` and unknown field `priority` |

**Isolation:** every mandatory check has golden scenarios where it is the *only* failing check:
- stock: DEMO-002 G1, G2, G3;
- lead time: DEMO-003 G1, G2;
- spend: DEMO-004 G1, G2;
- allowlist: DEMO-001 G3, DEMO-005 G1, G3.

All figures were computed by hand and cross-checked with a throwaway calculation (not committed). T6 will reproduce them with the real calculator.

---

## 4. Tests and commands

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\build_knowledge_pack.py                          # build approved pack
.\.venv\Scripts\python.exe scripts\build_knowledge_pack.py tests\fixtures\knowledge  # build fixtures
.\.venv\Scripts\python.exe scripts\build_knowledge_pack.py --check                  # "knowledge pack up to date"
.\.venv\Scripts\python.exe scripts\build_knowledge_pack.py tests\fixtures\knowledge --check
.\.venv\Scripts\python.exe -m pytest                                                # 328 passed, 11 deselected
.\.venv\Scripts\python.exe -m pytest -m integration                                 # 11 passed
```

| File | Tests | Verifies |
|---|---|---|
| `test_master_data.py` | 12 | Loads through `ReferenceRepository.add_master_data`; reload idempotent (0 inserted); conflicting supplier status rejected and not overwritten; all BRD roles incl. an inactive manager; every allowlist status; contract refs resolve to the manifest; logistics modes; records marked synthetic; **no API keys, passwords or emails** in any dataset file |
| `test_knowledge_pack.py` | 21 | Manifests consistent with sources and users; 3 approved docs covering contract/SOP/supplier policy; complete metadata (contracts carry expiry); approval explicit and by a domain expert, drafts carry no approval data; every claim tag covered; PDFs match checksums; **byte-deterministic rebuild**; contract, SOP and policy facts match master data; dates in text match the manifest; synthetic/fixture markers; classification identifies superseded, unapproved and stale documents (incl. the review-date boundary); registration through `KnowledgeRepository` excludes draft and superseded versions; idempotent re-registration; conflicting metadata rejected; injection fixture has no tags |
| `test_cases.py` | 11 | One documented outcome per signal file; valid signals validate, the invalid one fails for each defect separately; all IDs exist in master data; all four routes covered; each check has an isolating golden; failed checks name violations; positive and negative conditions present; documented figures internally consistent; feasible lists match; evidence expectations agree with document dates; out-of-scope suppliers documented as evidence-unsupported |

**Result:** default suite **328 passed** (284 from T1–T3 unchanged + 44 new); integration **11 passed**. One test of mine initially failed: Pydantic reports field errors before model-level rules, so the invalid signal showed only the `priority` error. The test now checks each defect separately.

---

## 5. T2/T3 integrity
- No changes to `models/`, `persistence/`, `db/migrations/`, `graph/`, `main.py` or any repository interface.
- All 284 earlier tests still pass.
- Dataset loading uses only existing repository methods (`add_master_data`, `register_document`, `list_approved_policy_sources`, `get_policy_source`).

---

## 6. Unresolved assumptions and data limitations
1. **Single catalogue item.** All suppliers supply only `ITEM-VALVE-200`; the T2 schema stores capacity per supplier, not per item.
2. **No logistics capacity.** Logistics options have no capacity field (plan A13). The documents state no logistics capacities, so nothing contradicts the data.
3. **Severity condition not enforced.** The SOP's air-freight permission applies to high/critical disruptions. All cases are high or critical; evidence validation (tag-based) does not check severity, so a low-severity case would need an extra rule.
4. **Expiry date is manifest-only.** `expiry_date` is documented in the manifest but not stored in the T2 schema; staleness uses `review_due_date` (plan D3). No case reaches an expiry date.
5. **Missing-evidence variant.** The stale-evidence case (DEMO-006) covers the "missing, stale or insufficient" requirement. A *missing*-evidence variant (e.g. an index built without the SOP) and *index-outdated* states are best produced in T5 from these documents rather than as extra cases.
6. **Golden proposals vs live output.** Golden proposals are fixed test inputs; live Groq proposals will differ, and only the deterministic outcomes are reproducible.
7. **Test-only CSV loader.** T8 implements the production CSV import with row-level error reports.

---

## 7. BRD v1.3 mapping

| BRD ref | Requirement | T4 delivery |
|---|---|---|
| §3, §5 | 3–5 synthetic cases; up to three approved knowledge documents | 7 cases; 3 approved documents (+4 test-only fixtures) |
| §5 | Text-based PDF and structured CSV/JSON inputs | Deterministic text PDFs; CSV master data; JSON signals |
| §5.1 | One synthetic disruption signal with supplier/inventory data | Signal files reference SUP-AURORA / ITEM-VALVE-200 with consistent master data |
| §5.1 | Contract, SOP and supplier-policy evidence | One approved document of each type with explicit, citable facts and manifest tags |
| §5.1, §13 | Four deterministic checks; feasible only if all pass and evidence-supported | Golden scenarios with expected per-check results; each check isolated |
| §5.2, §13 | Missing/stale evidence → manual review | DEMO-006 (stale SOP); superseded/draft/stale fixtures for exclusion tests |
| §6 | Fewer than two feasible → regenerate or manual review | DEMO-002 to DEMO-005 expected routes |
| §5.2 | Invalid input → controlled error | DEMO-007 |
| §7 | Only synthetic or approved data; no secrets | Synthetic notice and markers; secret/PII scan test |
| §7 | Untrusted content cannot change rules | Prompt-injection fixture with no tags (used in T9) |
| §9 | User, Disruption, Supplier, InventoryItem, LogisticsOption, PolicySource entities | CSVs + manifest load into the T2 models through T3 repositories |
| §15 | Synthetic data and a prepared knowledge pack | This deliverable |
