"""Liveness and readiness endpoints.

``/ready`` reports each component separately and never returns secret values.
Components implemented in later milestones are reported as ``not_implemented``
and do not count towards readiness until they exist.
``/ready`` is restricted to administrators (T10, plan §11.2); ``/health`` needs no identity.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Request

from config.settings import EMBEDDING_MODEL_NAME
from models.domain import User
from routers.security import ADMINS, require_roles
from persistence.checkpointer import checkpointer_report
from services.vector_index import file_sha256
from persistence.db import connectivity_report
from persistence.migrations import current_version, discover


def latest_version() -> int:
    migrations = discover()
    return migrations[-1].version if migrations else 0

health_router = APIRouter(tags=["Observability"])


def _vector_index_status(state) -> dict[str, Any]:
    """Active index build present and its file matches the recorded checksum (no model load)."""
    try:
        build = state.repos.knowledge.get_active_index_build()
        if build is None:
            return {"status": "missing", "detail": "run `python cli.py ingest`"}
        path = state.settings.index_dir / f"{build.index_build_id}.faiss"
        if not path.exists() or file_sha256(path) != build.index_file_sha256:
            return {"status": "error", "index_build_id": build.index_build_id, "detail": "index file missing or modified"}
        return {"status": "ok", "index_build_id": build.index_build_id, "embedding_model": build.embedding_model}
    except Exception as exc:
        return {"status": "error", "detail": type(exc).__name__}

REQUIRED_COMPONENTS = ("database", "checkpointer", "groq_api_key")


@health_router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}


@health_router.get("/ready")
def ready(request: Request, _: User = Depends(require_roles(ADMINS))) -> dict[str, Any]:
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
    components["embedding_model"] = {"status": "configured", "model": EMBEDDING_MODEL_NAME,
                                     "detail": "loaded lazily on first use"}
    components["vector_index"] = _vector_index_status(state)

    is_ready = all(components[name]["status"] == "ok" for name in REQUIRED_COMPONENTS)
    return {"ready": is_ready, "components": components, "config": settings.public_dict()}
