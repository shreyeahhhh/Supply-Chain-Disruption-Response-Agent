"""FastAPI application for the Supply Chain Disruption Response Agent (BRD v1.3).

T1 scope: application skeleton, configuration, SQLite connectivity, LangGraph
checkpointer initialisation, and health/readiness endpoints. Workflow endpoints
arrive in T10.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config.settings import LLM_PROVIDER, Settings, get_settings
from persistence.checkpointer import open_checkpointer
from persistence.database import Database
from persistence.repositories import Repositories
from routers.health_routes import health_router

logger = logging.getLogger("supply_chain_agent")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings.storage_dir.mkdir(parents=True, exist_ok=True)
        app.state.settings = settings
        app.state.db = Database.open(settings.app_db_path)  # applies migrations (forward-only, checksummed)
        app.state.app_db = app.state.db.connection  # diagnostics for /ready only
        app.state.repos = Repositories.create(app.state.db)
        app.state.checkpointer, app.state.checkpoint_db = open_checkpointer(settings.checkpoint_db_path)
        logger.info("Started: provider=%s model=%s", LLM_PROVIDER, settings.groq_model)  # never the key
        try:
            yield
        finally:
            app.state.checkpoint_db.close()
            app.state.db.close()

    app = FastAPI(
        title="Supply Chain Disruption Response Agent",
        description="Evidence-grounded, human-approved disruption response workflow (BRD v1.3).",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    app.include_router(health_router)
    return app


app = create_app()
