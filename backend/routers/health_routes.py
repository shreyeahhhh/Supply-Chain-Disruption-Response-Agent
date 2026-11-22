"""Liveness and readiness endpoints.

``/ready`` reports each component separately and never returns secret values.
Components implemented in later milestones are reported as ``not_implemented``
and do not count towards readiness until they exist.
Role restriction of ``/ready`` (administrator) arrives with the identity service in T10.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Request

from persistence.checkpointer import checkpointer_report
from persistence.db import connectivity_report
from persistence.migrations import current_version, discover


def latest_version() -> int:
    migrations = discover()
    return migrations[-1].version if migrations else 0

health_router = APIRouter(tags=["Observability"])

REQUIRED_COMPONENTS = ("database", "checkpointer", "groq_api_key")


@health_router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}


@health_router.get("/ready")
async def ready(request: Request) -> dict[str, Any]:
    state = request.app.state
    settings = state.settings
    components: dict[str, dict[str, Any]] = {}

    try:
        report = connectivity_report(state.app_db)
        report["schema_version"] = current_version(state.app_db)
        ok = (
            report["select_1"]
            and report["journal_mode"] == "wal"
            and report["foreign_keys"]
            and report["schema_version"] == latest_version()
        )
        components["database"] = {"status": "ok" if ok else "error", **report}
    except Exception as exc:  # report, never raise
        components["database"] = {"status": "error", "detail": type(exc).__name__}

    try:
        report = checkpointer_report(state.checkpoint_db)
        components["checkpointer"] = {
            "status": "ok" if report["has_checkpoints_table"] else "error",
            "backend": "langgraph-checkpoint-sqlite",
        }
    except Exception as exc:
        components["checkpointer"] = {"status": "error", "detail": type(exc).__name__}

    components["groq_api_key"] = {
        "status": "ok" if settings.groq_api_key_configured else "missing",
        "model": settings.groq_model,
    }
    components["embedding_model"] = {"status": "not_implemented", "milestone": "T5"}
    components["vector_index"] = {"status": "not_implemented", "milestone": "T5"}

    is_ready = all(components[name]["status"] == "ok" for name in REQUIRED_COMPONENTS)
    return {"ready": is_ready, "components": components, "config": settings.public_dict()}
