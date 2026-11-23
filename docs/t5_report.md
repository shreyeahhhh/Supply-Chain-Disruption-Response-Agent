# T5 report: ingestion and retrieval

Date: 2026-11-23 · Branch `brd-v1.3-backend` · Python 3.12.10 · sentence-transformers 6.3.0 · faiss-cpu 1.16.0 · pymupdf 2.1

**Scope:** PDF parsing, chunking, embeddings, FAISS index, top-3 retrieval, document validity, evidence assessment and persistence.

**Not built:** Groq generation, business calculations or constraint validation, LangGraph nodes, approval or manual-review workflow, frontend, and the production CSV import.

---

## 0. Pre-T5 items

| # | Item | Resolution |
|---|---|---|
| 1 | Dataset scope | `expected_outcomes.json` now has `dataset_scope`: **official MVP cases DEMO-001…005**; **negative-test fixtures DEMO-006, DEMO-007**. Each case carries `dataset_role`. A test pins exactly five official cases. All seven cases and their tests are kept |
| 2 | Severity-dependent air freight | The approved manifest now records `applicable_severities: ["high","critical"]` on the SOP s5 `expedited_air_freight` tag. `KnowledgeCatalog.tag_conditions()` exposes it, and every retrieval hit carries `conditions`. Retrieval does **not** treat the tag alone as authorisation. **T6 must reject air-freight actions for low/medium severity** (negative test to be added with that validation logic). Recorded in plan Revision 3.2 |
| 3 | Document expiry | Enforced at retrieval time without a schema change; see §3. Optional migration 0003 proposed, not implemented |
| 4 | Groq key exposure | **Resolved** (details below) |

**Key exposure, what was done:**
- **Key moved:** the key is now in `backend/.env`, which is gitignored (`git check-ignore` confirms).
- **Placeholder restored:** `backend/.env.example` was restored to the committed version, with `GROQ_API_KEY=replace-with-your-groq-api-key`.
- **Scans:** a pattern scan for `gsk_…` keys found **0** occurrences in tracked and untracked (non-ignored) files, the staged index, all commits, and the `_backup` copy.
- **Rotation recommended:** the key's value appeared in this assistant session's transcript (a file-change notification displayed it), so it has been shared outside your local environment. **Rotate it in the Groq console** and put the new value only in `backend/.env`.

---

## 1. Files created or modified

| File | Status | Purpose |
|---|---|---|
| `backend/services/errors.py` | new | `IngestionError`, `DocumentParseError`, `EmbeddingError`, `VectorIndexError`, `RetrievalError` |
| `backend/services/pdf_text.py` | new | PyMuPDF per-page extraction; banner, heading and page-count checks; text-PDF requirement |
| `backend/services/chunker.py` | new | Section-aware character chunker (BRD §15 bounds) |
| `backend/services/embedding_service.py` | new | The single fixed model `all-MiniLM-L6-v2` (lazy load, normalised, shape/finite/norm checks) |
| `backend/services/vector_index.py` | new | The single store: FAISS `IndexFlatIP`, native file (no pickle), atomic write, checksum-verified load |
| `backend/services/ingestion_service.py` | new | Validate → register → select eligible documents → extract → verify against source → chunk → embed → index → persist |
| `backend/services/retrieval_service.py` | new | Relevance-based query plan, top-3 search, validity per hit, per-query and overall assessment, persistence |
| `backend/services/knowledge_manifest.py` | modified | `applicable_severities` on tags; `document_validity()` (adds not-yet-effective and expired); `KnowledgeCatalog` |
| `backend/config/settings.py` | modified | `RETRIEVAL_MIN_SIMILARITY` (default 0.30, calibrated) |
| `backend/routers/health_routes.py` | modified | `/ready` reports active index and checksum, and the embedding model (not loaded) |
| `backend/cli.py` | new | `python cli.py ingest` (approved pack only) |
| `backend/scripts/evaluate_retrieval.py` | new | Reproducible quality and performance measurement |
| `backend/data/retrieval_golden.json` | new | Golden target section per query |
| `backend/data/cases/expected_outcomes.json` | modified | `dataset_scope` + `dataset_role` (no outcome changed) |
| `backend/knowledge_pack/manifest.json`, `tests/fixtures/knowledge/manifest.json` | modified | `applicable_severities` added (JSON re-indented; no PDF or text change, checksums unchanged) |
| `backend/tests/support/knowledge.py` | new | Shared loader, deterministic `FakeEmbedder`, pack-copy helpers |
| `backend/tests/knowledge/*` (6 files) | new | 87 unit tests |
| `backend/tests/integration/test_retrieval_quality.py` | new | 9 real-model tests |
| `backend/tests/dataset/test_cases.py`, `backend/tests/api/test_health.py` | modified | Five-official-cases test; `/ready` expectations |
| `BACKEND_IMPLEMENTATION_PLAN.md` (outside repo) | modified | Revision 3.2 decisions |

**Unchanged:** `models/`, `persistence/` (repositories and interfaces), `db/migrations/`, `graph/`. No schema change.

---

## 2. Architecture and interfaces

```
knowledge_pack/manifest.json + PDFs + checksums.json
        │  IngestionService(repos, embedder, settings, [KnowledgeSource], allow_test_only=False).build()
        ▼
 validate manifest (sources, tags, approver = active domain expert in users)  → IngestionError
 verify every PDF SHA-256 against checksums.json                              → IngestionError
 register ALL document versions        (KnowledgeRepository.register_document)
 select latest approved version per doc_id (draft/retired/superseded excluded, reported)
 extract (PyMuPDF) → verify text == approved Markdown source                   → DocumentParseError / IngestionError
 chunk (section-aware) → embed (MiniLM, normalised) → FAISS IndexFlatIP → storage/index/{build}.faiss
 persist build + chunks (KnowledgeRepository.add_index_build) → activate_index_build
        ▼
RetrievalService(repos, embedder, settings, [KnowledgeSource]).retrieve(run_id, retrieval_round, queries, as_of)
 active build? index file present + checksum? same embedding model?          → retrieval_error
 manifests hash == build.manifest_sha256 and latest approved set == indexed set? → else index_outdated
 per query: candidates = indexed chunks of the query's doc_type; rank by cosine (ties: vector row); keep top 3
 per hit:   document_validity(signal date) + similarity threshold → status
 per query: index_outdated | stale_source | evidenced | not_evidenced (with "Not Evidenced" reason)
 overall:   retrieval_error > index_outdated > stale_source > evidenced(all) > insufficient_evidence(some) > not_evidenced(none)
 persist:   EvidenceRepository.record_retrieval (idempotent per round)
```

**Key types:**
- `KnowledgeSource(manifest_path)`.
- `IngestionReport` (build id, indexed/excluded documents, chunk lengths, index sha, timings).
- `RetrievalQuery(query_id, doc_type, tag|None, text)`.
- `Hit(rank, chunk_id, score, doc_id, doc_name, version, doc_type, page, section_id, tags, conditions, status, text)`.
- `QueryResult(query, hits, status, detail)`.
- `RetrievalOutcome(results, overall, usable_chunk_ids, index_build_id, reason)`.
- `build_query_plan(disruption, suppliers, item, logistics_options)`.

**Query plan** (deterministic; relevance per plan §9.2):
- Q-ALT if an alternate supplier exists; Q-AIR if an air option exists; Q-STD if sea/road/rail exists; Q-INV if available on hand > 0; Q-ALLOW and Q-SPEND always.
- A doc-type coverage query (`Q-COV-*`, no tag) is added for any of contract/SOP/supplier policy not otherwise queried (BRD §5.1).

**Failure handling:** nothing is fabricated.
- **Ingestion errors** abort the build. No new build is activated, and the previous active build stays active.
- **Retrieval errors** produce `retrieval_error` assessments for every query, **no evidence rows** and `usable_chunk_ids == []`.

**Separation of fixtures:** test-only manifests are refused unless `allow_test_only=True`. Tests build combined indexes in temporary storage; the CLI and default service can never ingest fixtures.

**Chunk identity:** `chunk_id = {index_build_id}:{doc}:v{n}:{section}:c{i}`. Build IDs are a deterministic hash of manifests, document versions and SHA-256s, model, dimension and chunk parameters. Several builds can coexist (needed after a document correction) without key collisions and without changing the T2/T3 schema or interfaces.

---

## 3. Document eligibility and expiry logic

`document_validity()` is the single rule. A document is **usable approved evidence** on the signal date only if **all** of the following hold. Reported reason precedence follows the table order; boundary dates count as valid.

| Condition | Source of truth | Failing status |
|---|---|---|
| Approved | `policy_sources.approval_status` (DB) | `unapproved` |
| Latest approved version | DB (newer approved version of same `doc_id`) | `superseded` |
| Effective on the signal date | `policy_sources.effective_date` (DB) | `not_yet_effective` |
| Not expired | `expiry_date` from the **hash-verified manifest** (`KnowledgeCatalog`) | `expired` |
| Review not overdue | `policy_sources.review_due_date` (DB) | `stale_review_expired` |

Enforcement happens at two levels:
1. **Index time (static, deterministic):** only approved, latest-version documents are indexed. Drafts, retired and superseded versions never enter the index.
2. **Retrieval time (signal-date dependent):** every top-3 hit is re-checked. Any invalid document in a query's top 3 makes that query `stale_source`, which routes to manual review before generation (T9).

### Why the manifest is trusted for expiry
`index_builds.manifest_sha256` records the combined SHA-256 of the manifests used for the build. Retrieval recomputes it. If the manifest changed (including its expiry dates) without re-indexing, every query becomes `index_outdated` (tested). Expiry is therefore never ignored, and the manifest cannot be edited silently.

### Persistence of invalid hits
`stale_review_expired`, `superseded` and `below_threshold` hits are stored in `retrieved_evidence` with that status. The T2 CHECK constraint has no value for `expired` / `not_yet_effective`. Those hits are **not stored as evidence rows**; they are recorded in the query's `evidence_assessments.detail` (chunk ID, status, score) and set the query to `stale_source`. Tests cover both paths.

### Proposed optional migration 0003 (NOT implemented; for your decision)
- `ALTER TABLE policy_sources ADD COLUMN expiry_date TEXT` (nullable, date CHECK);
- `ALTER TABLE section_tags ADD COLUMN applicable_severities_json TEXT`.

**Benefit:** expiry and severity conditions become visible and queryable in SQLite rather than only in the manifest. Extending `retrieved_evidence.evidence_status` to include `expired`/`not_yet_effective` would need a SQLite table rebuild, so I recommend keeping the current detail-based record instead. The current solution is complete and enforced without 0003.

---

## 4. Chunking and embedding configuration

| Setting | Value |
|---|---|
| Chunk size / overlap | 700 / 80 characters (settings; validated 500–800 / 50–100) |
| Chunk bounds | ≤ size; ≥ 500 except a section's final chunk; overlap 50–100 between consecutive chunks of a section; word-boundary cuts, hard cut only without whitespace |
| Section-aware | Chunks never cross sections, so each chunk inherits exactly one section's manifest tags |
| Embedded text | `"{title}. {heading}. {chunk text}"` (stored chunk text is the exact body slice, with offsets) |
| Model | `sentence-transformers/all-MiniLM-L6-v2`, 384-d, `normalize_embeddings=True`, CPU |
| Index | FAISS `IndexFlatIP` (exact cosine), native file, SHA-256 verified |
| Top-k | 3 per query (fewer only if the doc-type pool is smaller) |
| Similarity threshold | 0.30 (`RETRIEVAL_MIN_SIMILARITY`) |

**Production pack chunk lengths (honest note):** 15 chunks, lengths 187–516 characters, **one chunk per section**. Every section of the three approved documents is shorter than the 700-character chunk size, so no section is split and no overlap occurs in the production index; 14 of 15 chunks are under 500 characters.
- **Why:** merging sections to reach 500 would mix sections with different manifest tags and break evidence traceability.
- **Where the bounds are proven:** the 500–800 / 50–100 behaviour is tested on long texts (5 lengths × 4 parameter sets, hard-cut and word-boundary cases).
- **If you want production chunks within 500–800:** the documents' sections would need to be lengthened (a T4 data change, which I have not made).

**Threshold calibration (real model):** golden target chunks scored **0.554–0.851**; deliberately off-topic queries scored at most **0.121** against any chunk. 0.30 leaves margin on both sides. The threshold separates relevant from irrelevant text; it does not separate a target section from its neighbours in the same document (scores up to 0.686). That is handled by manifest tags, never by similarity.

---

## 5. Retrieval results against the golden queries (real model)

Measured with `python scripts/evaluate_retrieval.py` (fresh temp storage):
- **Scope:** 6 cases with valid signals (DEMO-001…005 official, DEMO-006 fixture) × 6 queries = **36 queries**.
- **Golden targets:** `data/retrieval_golden.json`.
- **Expected assessments:** `expected_outcomes.json`.

| Metric | Result |
|---|---|
| hit@1 (target section ranked first) | **36/36 = 1.00** |
| hit@3 | 1.00 |
| MRR | 1.00 |
| Per-query assessment agreement | **36/36 = 1.00** |
| Overall assessment per case | DEMO-001…005 `evidenced` (expected `evidenced`); DEMO-006 `stale_source` (expected `stale_source`) |
| Lowest rank-1 target score | 0.554 (Q-ALLOW) |
| Smallest rank-1 vs rank-2 margins (DEMO-001) | Q-AIR 0.739 vs 0.680; Q-ALT 0.758 vs 0.686 |

| Query | Rank-1 (all cases) | Score |
|---|---|---|
| Q-ALT | CTR-AURORA-2026 s3 (alternate sourcing) | 0.758 |
| Q-AIR | SOP-DISR-001 s5 (air freight) | 0.739 |
| Q-STD | SOP-DISR-001 s4 (standard freight) | 0.612 |
| Q-INV | SOP-DISR-001 s3 (on-hand inventory) | 0.569 |
| Q-ALLOW | POL-SUPPLIER-003 s2 (approved supplier list) | 0.554 |
| Q-SPEND | POL-SUPPLIER-003 s3 (spend control) | 0.851 |

**Limits of these numbers:**
- **Small candidate pools:** each query searches only its document type's 4–7 chunks.
- **Queries and documents written together:** I wrote the query texts and the documents.
- **What they show:** the pipeline ranks the correct, tagged section first and produces the documented assessments on this pack.
- **What they don't show:** they are **not** a general retrieval-accuracy claim. A labelled evaluation set would be needed for that (BRD §15).

---

## 6. Tests and commands

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest                                   # 416 passed, 20 deselected
.\.venv\Scripts\python.exe -m pytest -m integration                    # 20 passed
.\.venv\Scripts\python.exe scripts\evaluate_retrieval.py               # metrics in §5
.\.venv\Scripts\python.exe scripts\build_knowledge_pack.py --check     # knowledge pack up to date
.\.venv\Scripts\python.exe scripts\build_knowledge_pack.py tests\fixtures\knowledge --check
```

| Requirement | Tests |
|---|---|
| PDF text extraction | `test_pdf_and_index.py`: extracted body equals the approved source for all 7 PDFs (pack + fixtures), page numbers 1…n; missing, corrupt, wrong-document, page-count-mismatch, image-only and encrypted PDFs rejected |
| Chunk sizes and overlap | `test_chunker.py` (31): bounds over 20 length/parameter combinations, word boundaries, hard cuts, short sections, invalid parameters, determinism; `test_ingestion.py`: all production chunks ≤ 700 and tagged exactly as the manifest |
| Embedding dimensions and index persistence | Integration: 384-d, unit norm; unit: index round trip, scores = dot products, checksum/dimension/missing/corrupt file errors, identical vectors → identical file |
| Top-3 behaviour | Exactly 3 ranked hits per query, scores descending, doc-type filter; fewer than 3 when the pool is smaller; deterministic results |
| Metadata and citations | Every hit's doc, version, page, section, text equal the stored chunk; chunk IDs carry the build; 18 persisted evidence rows with document names; assessments carry per-hit detail |
| Exclusions | Draft and superseded never indexed (combined index); stale (DEMO-006) → `stale_source` and stored as `stale_review_expired`; **expired** contract → `stale_source`, not stored as evidence, recorded in detail; **not-yet-effective** → `stale_source`; newer approved version → `index_outdated` with v3 hits `superseded`; manifest edited after build → `index_outdated`; stale fixture contract never usable |
| Prompt injection | Injection text retrieved only as data, with no tags or conditions; cannot evidence a tagged query; cannot enter another doc type's pool; top-3 unchanged; real-model test: DEMO-001 rank-1 sections and statuses unchanged with fixtures indexed |
| Missing evidence | Index without the SOP → Q-AIR/Q-STD/Q-INV `not_evidenced` with "Not Evidenced" reason, overall `insufficient_evidence`; all below threshold → `not_evidenced`, no usable chunks |
| Retrieval failures | No active index, deleted file, corrupted file, embedding failure → `retrieval_error`, no evidence rows, no usable chunks, assessments persisted |
| Determinism and idempotency | Same build ID and **byte-identical index** on rebuild (fake and **real** model); retrieval-round replay stores nothing twice; changed chunk size → new build, no collisions |
| Ingestion safety | Test-only pack refused; tampered PDF; PDF text ≠ source; approver not a domain expert; missing checksums; approved version without source |
| Golden quality (real model) | 6 cases × 6 queries: target section rank 1 and assessments equal the documented expectations |
| Validity rules | 11 boundary cases + precedence; catalog exposes expiry and the air-freight severity condition; fingerprint changes with any manifest byte |

**Counts:**
- **Default suite:** **416 passed** (328 from T1–T4 + 87 knowledge unit tests + 1 five-official-cases test).
- **Integration suite:** **20 passed** (11 from T1 + 9 new).
- **T1–T4 tests:** all still pass; `test_health.py` expectations were updated because `/ready` now reports the real index status.

**Defects found during T5:**
- **Test parameter:** a chunker test asserted two chunks for a 701-character text with size 800 (one chunk is correct); fixed in the test.
- **First smoke-run embedding time:** 93 s, caused by cold model loading. It is now measured separately (below).

---

## 7. Performance (this machine, CPU, warm Hugging Face cache)

| Step | Time |
|---|---|
| Model load (`SentenceTransformer(...)`) | 12.8 s in a fresh process; ~93 s on the first-ever cold load (one-off) |
| Index build: validate+register / extract+chunk / embed 15 chunks / write / persist | 0.009 / 0.019 / 0.261 / 0.016 / 0.002 s, **total 0.31 s** |
| Retrieval of one case (6 queries: embed + search + assess) | **22–26 ms** |
| Real-model integration suite (9 tests incl. 3 index builds) | 14 s |

The model should be loaded at application start-up (T10 lifespan) so the 12.8 s is not paid inside the 60 s case budget. Retrieval and ingestion are negligible relative to that budget.

---

## 8. BRD v1.3 compliance mapping

| BRD ref | Requirement | Implementation |
|---|---|---|
| §5, §8 | Parse text-based PDF (PyMuPDF) | `pdf_text.extract_sections`; text-PDF and integrity checks |
| §5, §15 | Chunking 500–800 / 50–100 | `chunker.chunk_spans` (section-aware; see §4 note on short sections) |
| §5, §15 | One fixed embedding model, one vector store | MiniLM (fixed constant, not configurable), FAISS `IndexFlatIP` only |
| §5, §15 | Top-3 retrieval per query | `TOP_K = 3`, deterministic ranking |
| §5, §7 | Source references / citations | Hits and `retrieved_evidence` carry doc name, version, approval, page, section, chunk ID, score |
| §5.1 | Retrieve contract, SOP and supplier-policy evidence | Query plan covers all three doc types (coverage queries if needed) |
| §5.2 | Approved evidence only; missing/stale → Not Evidenced / Insufficient Evidence → manual review | Index holds approved latest versions only; validity per hit; `not_evidenced`, `insufficient_evidence`, `stale_source`, `index_outdated` |
| §5 | Persist retrieved evidence, model/embedding config, timestamps | `EvidenceRepository.record_retrieval`; `index_builds` (model, dim, chunk params, manifest hash, file hash) |
| §6 | Retrieval failures → controlled path | `retrieval_error` outcome, no fabricated evidence (routing in T9) |
| §7 | Missing evidence not converted into a claim | No usable chunk → explicit Not Evidenced; nothing synthesised |
| §7 | Untrusted content cannot change rules | Tags/conditions only from the approved manifest; rules independent of text; injection tests |
| §7 | Only synthetic/approved data | Approved synthetic pack only; fixtures refused for the production index |
| §10 | Reliability, explainability | Typed errors; assessment detail per query |
| §12 | RAG pipeline and evidence retrieval (25 %) | This milestone |

---

## 9. Remaining assumptions, limitations and unverified behaviour
1. **Short production chunks.** All sections are shorter than the chunk size, so production chunks are 187–516 characters and no overlap occurs in the production index (§4). The bounds are proven on long texts only.
2. **Severity rule not yet enforced.** It is recorded and exposed, but enforcement and its negative test belong to T6 validation.
3. **Expiry and severity live only in the manifest.** Integrity is guaranteed by the build's manifest hash; optional migration 0003 proposed (§3).
4. **Expired / not-yet-effective hits aren't evidence rows.** They are recorded in the assessment detail (T2 CHECK has no status for them).
5. **Retrieval ignores supplier scope.** Retrieval checks tag presence; supplier/mode scope is validated per action in T6 (plan §9.3).
6. **Optimistic quality metrics.** Small pools and queries written alongside the documents; not a general accuracy claim (§5).
7. **Model load time.** 12.8 s warm and ~93 s cold; the model should be preloaded at start-up (T10).
8. **Ingest CLI depends on T8.** `cli.py ingest` needs the approving Domain Expert in the users table; the production CSV import arrives in T8.
9. **Untested environments.** Behaviour on a machine without the Hugging Face cache and without network access: model loading fails with `EmbeddingError` (mapped to `retrieval_error`), but this was not exercised offline.
