"""Liveness and readiness routes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter

from services import workflow_service

health_router = APIRouter()


@health_router.get("/health", tags=["Observability"])
async def health() -> dict[str, str]:
    """Return process liveness without loading heavy artifacts."""
    return {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}


@health_router.get("/ready", tags=["Observability"])
async def ready() -> dict[str, Any]:
    """Report whether the core model and workflow artifacts are available."""
    report = workflow_service.ensure_required_artifacts()
    is_ready = (
        report["disruption_classifier"]
        and report["cost_predictor"]
        and report["feature_config"]
        and report["langgraph_langchain_installed"]
    )
    return {"ready": is_ready, "artifacts": report}
