# Baseline test report — legacy suite (T0)

**Code under test:** baseline commit `7cc84db` (original repository, unmodified).
**Environment:** `D:\p1\League\_envs\legacy` (Python 3.12.10, Windows 11), installed with `pip install -r requirements.txt` (exit 0, `pip check` clean).
**Command (run from the repository root):**

```powershell
D:\p1\League\_envs\legacy\Scripts\python.exe -m pytest -q -p no:cacheprovider tests
```

## Result

| Outcome | Count |
|---|---|
| Passed | **144** |
| Failed | **5** |
| Skipped | 0 |
| Errors | 0 |
| Duration | 14.70 s |

## Failures (all 5 share one cause)

```
FAILED tests/test_architecture.py::test_public_route_is_registered_once[GET-/health]
FAILED tests/test_architecture.py::test_public_route_is_registered_once[GET-/ready]
FAILED tests/test_architecture.py::test_public_route_is_registered_once[POST-/resolve]
FAILED tests/test_architecture.py::test_public_route_is_registered_once[POST-/approve/{thread_id}]
FAILED tests/test_architecture.py::test_public_route_is_registered_once[POST-/feedback]
E   AttributeError: '_IncludedRouter' object has no attribute 'path'   (tests\test_architecture.py:32)
```

**Cause:** dependency drift, not application logic.
- The legacy `requirements.txt` allows `fastapi>=0.115,<1`, which now resolves to **FastAPI 0.165.0**.
- In that version, `app.routes` contains `_IncludedRouter` objects for routers added with `include_router`, so the test's `route.path` access fails.
- The routes themselves are registered: the other API tests exercise `/health`, `/ready`, `/resolve`, `/approve` and `/feedback` successfully.
- The new backend's equivalent test reads `app.openapi()["paths"]` instead.

## Warnings
One `LangChainPendingDeprecationWarning` from `langgraph.checkpoint.serde.jsonplus` (legacy LangGraph 0.3.34).

## Notes
- The legacy suite mocks every model, LLM and retrieval call; these results say nothing about live model behaviour.
- The legacy code is not modified. It stays in the repository root until T11 verification of the new backend.
