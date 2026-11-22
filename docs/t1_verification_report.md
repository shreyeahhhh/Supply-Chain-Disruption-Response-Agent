# T1 verification report — dependencies and application skeleton

Date: 2026-11-22 · Branch: `brd-v1.3-backend` · Python 3.12.10 · Windows 11 x64

## 1. Commands executed (all from `backend/` unless noted)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt          # exit 0
.\.venv\Scripts\python.exe -m pip check                                 # "No broken requirements found."
.\.venv\Scripts\python.exe -m pip freeze  > requirements.lock           # 99 packages (+2 header comment lines)
.\.venv\Scripts\python.exe -m pytest                                    # default suite
.\.venv\Scripts\python.exe -m pytest -m integration -v                  # real-library smoke tests
# lock reproducibility: fresh venv outside the repo
python -m venv D:\p1\League\_envs\lockcheck
D:\p1\League\_envs\lockcheck\Scripts\python.exe -m pip install -r requirements.lock   # exit 0
D:\p1\League\_envs\lockcheck\Scripts\python.exe -m pip check                          # clean
# real server: uvicorn main:app on 127.0.0.1:8765, GET /health and GET /ready, then terminate
```

## 2. Dependency installation

| Check | Result |
|---|---|
| Install from `requirements.txt` (direct pins) | ✅ exit 0, no conflicts, nothing forced |
| `pip check` | ✅ No broken requirements |
| `requirements.lock` | 99 packages, LF line endings |
| Reinstall from lock into a fresh venv | ✅ exit 0; `pip check` clean; `pip freeze` of the fresh venv equals the lock exactly (99/99) |
| Removed packages absent | ✅ `langchain_community`, `langchain_openai`, `langchain_huggingface`, `xgboost` not installed |

Key resolved versions: `fastapi 0.165.0`, `starlette 1.10.0`, `pydantic 2.14.4`, `langgraph 1.2.24`, `langgraph-checkpoint 4.3.2`, `langgraph-checkpoint-sqlite 3.1.3`, `langchain-core 1.8.4`, `langchain-groq 1.2.1`, `groq 1.7.0`, `sentence-transformers 6.3.0`, `transformers 5.24.0`, `torch 2.15.0` (CPU wheel), `faiss-cpu 1.16.0`, `pymupdf 2.1`, `pandas 3.1.1`, `numpy 2.5.5`, `uvicorn 0.54.0`.

**Issues encountered:**
- **Slow downloads:** torch at ~330 KB/s; no failures.
- **Hugging Face symlink warning:** HF Hub warns that Windows symlinks are unavailable, so the model cache uses copies. This is harmless and can be silenced with `HF_HUB_DISABLE_SYMLINKS_WARNING=1`.
- **Lock file line endings:** the first lock file had mixed CRLF/LF endings, which made a naive diff report every line as different. It is now normalised to LF.

## 3. Test results

### Default suite (`pytest`, unit and API, no network): **22 passed**, 11 deselected (integration)
- `tests/unit/test_settings.py` (14): plan defaults; `GROQ_MODEL` configurable; non-Groq providers rejected; `*` CORS origin dropped; out-of-range chunk/attempt/effort/wait values rejected; API key absent from `repr` and `public_dict`.
- `tests/unit/test_db.py` (2): WAL, foreign keys enforced, `SELECT 1`; checkpointer `setup()` creates tables and is idempotent.
- `tests/api/test_health.py` (6): `/health` 200; `/ready` per-component report; not ready without key; ready with key and the key never appears in the response; storage files created; CORS without wildcard; no legacy routes registered.

One test (`test_only_t1_routes_are_registered`) initially failed because of **my test code**: FastAPI 0.165 exposes included routers as `_IncludedRouter` objects without `.path`. It was fixed by reading `app.openapi()["paths"]`; this is the same drift that breaks the legacy suite (see `baseline_test_report.md`).

### Integration suite (`pytest -m integration`): **11 passed** (16.9 s with the model cached; first run 82 s including the MiniLM download)

| Test | Verifies |
|---|---|
| `test_minilm_loads_and_produces_normalised_384d_embeddings` | Real `all-MiniLM-L6-v2` loads; `(4, 384)` float32; L2 norms = 1 ± 1e-5; distinct texts give distinct vectors |
| `test_faiss_inner_product_returns_expected_neighbours` | `IndexFlatIP` on the real embeddings returns the air-freight document for an "airplane" query and the allowlist document for a "vendor approved" query; scores equal the cosine dot products (±1e-5) |
| `test_faiss_index_round_trips_through_native_file_without_pickle` | `faiss.write_index`/`read_index` reproduces identical results (no pickle) |
| `test_pymupdf_writes_and_reads_text_pdf` | PyMuPDF creates a PDF and extracts its text |
| `test_chatgroq_builds_strict_json_schema_runnable_offline` | `ChatGroq(max_retries=0, cache=False)` constructs; settings retained; `with_structured_output(dict, method="json_schema", strict=True, include_raw=True)` builds a runnable. **No network call was made** |
| `test_checkpointer_interrupt_resume_after_reopen_in_process` | `SqliteSaver` pause → close connection → new connection/saver/graph → resume; request-changes loop to attempt 2, then approve → report. Interrupted node re-executes from the top on every resume: **4 pre-interrupt executions vs 2 post-interrupt for 2 interrupts** |
| `test_checkpointer_resumes_in_a_fresh_process` | **Real restart simulation:** process A starts and pauses; process B inspects the same pause; process C resumes with approve and completes; in the resuming process the node ran once from the top |
| `test_removed_packages_are_not_installed` (×4) | Removed stacks are absent |

One integration test initially failed because of **my test code**: the helper module was loaded with `importlib` without registering it in `sys.modules`, so LangGraph could not resolve the state type's postponed annotations (`NameError: Annotated`). Fixed by registering the module first. Production modules are imported normally and are unaffected, but the finding is recorded for T9.

### Real server check
`uvicorn main:app` started; `GET /health` → 200; `GET /ready` → `ready: true` with database, checkpointer and groq_api_key `ok`, and embedding_model / vector_index `not_implemented`. A sentinel API key appeared in **neither** the response nor the server log. `app.db` and `checkpoints.db` were created in the configured storage directory.

## 4. Verified vs unverified after T1

**Verified (tests actually run):**
- dependency resolution and lock reproducibility;
- MiniLM load, dimension and normalisation;
- FAISS with real embeddings, and native index persistence;
- SQLite connectivity and PRAGMAs;
- LangGraph 1.2.24 + checkpoint-sqlite 3.1.3 interrupt/resume across a connection reopen **and across separate processes**;
- node re-execution semantics;
- PyMuPDF write/read;
- offline construction of the Groq strict structured-output runnable;
- secret masking in settings, `/ready` and logs.

**Not verified yet (later milestones):**
- any live Groq call, strict-mode acceptance, real token counts, account rate limits and headers (T7);
- whether `langchain-groq` exposes response headers (T7);
- PyMuPDF byte-deterministic output (T4);
- the `langgraph_step` metadata key (T9);
- the 60 s end-to-end target (T11).

**Scope notes:**
- `/ready` has no role restriction yet; the identity service arrives in T10.
- No schema, ingestion, graph or workflow code exists yet (T2+).
