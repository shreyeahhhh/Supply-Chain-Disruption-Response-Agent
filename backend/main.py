"""FastAPI application for the Supply Chain Disruption Response Agent (BRD v1.3).

T1: application skeleton, configuration, SQLite connectivity, LangGraph checkpointer, health/readiness.
T10: identity and role checks, workflow endpoints on ``graph/runner.py``, knowledge sources and read-only
document Q&A, and consistent error responses.

Services are created once per application in the lifespan. ``create_app`` accepts optional ``embedder``,
``llm`` and ``knowledge_manifests`` so tests can supply deterministic doubles; production uses the real
MiniLM embedder (loaded lazily on first use) and the Groq client.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from pathlib import Path

from config.settings import BACKEND_ROOT, LLM_PROVIDER, Settings, get_settings
from graph.deps import GraphDeps
from graph.runner import WorkflowRunner
from persistence.checkpointer import open_checkpointer
from persistence.database import Database
from persistence.repositories import Repositories
from routers.errors import install_error_handlers
from routers.health_routes import health_router
from routers.identity_routes import router as identity_router
from routers.knowledge_routes import router as knowledge_router
from routers.notice_routes import router as notice_router
from routers.admin_routes import admin_router, knowledge_gov_router
from routers.reference_routes import router as reference_router
from routers.workflow_routes import RunLocks, router as workflow_router
from services.document_qa_service import DocumentQaService
from services.notice_reader import NoticeReader
from services.admin_service import AdminService
from services.knowledge_approval import KnowledgeApprovalService
from services.recovery_advisor import RecoveryAdvisor
from services.embedding_service import SentenceTransformerEmbedder
from services.errors import ModelProviderError
from services.ingestion_service import KnowledgeSource
from services.llm_service import GroqStructuredClient
from services.retrieval_service import RetrievalService
from services.scenario_generator import ScenarioGenerator

DEFAULT_MANIFESTS = (BACKEND_ROOT / "knowledge_pack" / "manifest.json",)


class UnconfiguredLlm:
    """Used when GROQ_API_KEY is missing: generation goes to manual review (provider_error) and Q&A returns 503."""

    model = None

    def complete_json(self, *args, **kwargs):
        raise ModelProviderError("GROQ_API_KEY is not configured", kind="auth")

logger = logging.getLogger("supply_chain_agent")


def create_app(settings: Settings | None = None, *, embedder=None, llm=None,
               knowledge_manifests: list[Path] | tuple[Path, ...] | None = None) -> FastAPI:
    settings = settings or get_settings()
    manifests = tuple(knowledge_manifests or DEFAULT_MANIFESTS)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings.storage_dir.mkdir(parents=True, exist_ok=True)
        app.state.settings = settings
        app.state.db = Database.open(settings.app_db_path)  # applies migrations (forward-only, checksummed)
        app.state.app_db = app.state.db.connection  # diagnostics for /ready only
        app.state.repos = Repositories.create(app.state.db)
        app.state.checkpointer, app.state.checkpoint_db = open_checkpointer(settings.checkpoint_db_path)
        app.state.knowledge_manifests = manifests
        model = llm or (GroqStructuredClient(settings) if settings.groq_api_key_configured else UnconfiguredLlm())
        sources = [KnowledgeSource(m) for m in manifests]
        retrieval = RetrievalService(app.state.repos, embedder or SentenceTransformerEmbedder(), settings, sources,
                                     drafts_dir=settings.knowledge_drafts_dir)
        generator = ScenarioGenerator(model, settings)
        app.state.runner = WorkflowRunner(GraphDeps(repos=app.state.repos, settings=settings, retrieval=retrieval,
                                                    generator=generator),
                                          app.state.checkpointer)
        app.state.recovery_advisor = RecoveryAdvisor(app.state.repos, generator, model, settings,
                                                     clock=app.state.runner.deps.clock)
        app.state.notice_reader = NoticeReader(app.state.repos, model, settings)
        app.state.document_qa = DocumentQaService(retrieval, model, settings)
        app.state.knowledge_approval = KnowledgeApprovalService(app.state.repos, retrieval.embedder, settings, sources)

        def apply_settings(new) -> None:
            """Swap the Settings object every service reads (admin settings changes; docs/design/admin_and_expert.md)."""
            app.state.settings = new
            app.state.runner.deps.settings = new
            generator.settings = new
            if hasattr(model, "_settings"):
                model._settings = new
            for holder in (app.state.recovery_advisor, app.state.notice_reader, app.state.document_qa, retrieval,
                           app.state.knowledge_approval):
                holder.settings = new

        app.state.admin_service = AdminService(app.state.repos, settings, apply_settings)
        app.state.admin_service.apply_saved()
        app.state.run_locks = RunLocks()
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
        allow_methods=["GET", "POST", "PUT", "PATCH"],
        allow_headers=["*"],
    )
    install_error_handlers(app)
    app.include_router(health_router)
    app.include_router(identity_router)
    app.include_router(workflow_router)
    app.include_router(knowledge_router)
    app.include_router(notice_router)
    app.include_router(admin_router)
    app.include_router(knowledge_gov_router)
    app.include_router(reference_router)
    return app


app = create_app()
