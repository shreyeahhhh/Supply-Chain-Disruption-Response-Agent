"""FastAPI application composition for the Supply Chain GenAI Agent."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config.constants import CORS_ORIGINS
from routers.health_routes import health_router
from routers.workflow_routes import workflow_router
from services import workflow_service

logger = logging.getLogger("supply_chain_api")


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Warm reusable artifacts at startup while keeping failures non-fatal."""
    try:
        workflow_service.warmup()
        logger.info("Startup warmup completed.")
    except Exception as exc:
        logger.warning("Warmup encountered a non-fatal error: %s", exc)
    yield


app = FastAPI(
    title="Supply Chain GenAI Agent API",
    description=(
        "HTTP wrapper around the LangGraph disruption-resolution workflow. "
        "Combines XGBoost disruption detection, FAISS RAG, and configurable LLM "
        "reasoning to produce auditable ERP/TMS execution payloads."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(CORS_ORIGINS),
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

app.include_router(health_router, prefix="")
app.include_router(workflow_router, prefix="")
