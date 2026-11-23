"""LIVE end-to-end graph run (pytest -m live_llm -s): DEMO-001 with the real Groq client (openai/gpt-oss-120b),
real MiniLM retrieval, T6 validation, the approval interrupt, a manager approval and the report.

Requires GROQ_API_KEY in backend/.env. Prints one LIVE_GRAPH line (never the key).
"""

from __future__ import annotations

import json
import shutil
import time

import pytest

from config.settings import load_settings
from graph.deps import GraphDeps
from graph.runner import WorkflowRunner
from persistence.checkpointer import open_checkpointer
from persistence.database import Database
from persistence.repositories import Repositories
from services.embedding_service import SentenceTransformerEmbedder
from services.ingestion_service import IngestionService, KnowledgeSource
from services.llm_service import GroqStructuredClient
from services.retrieval_service import RetrievalService
from services.scenario_generator import ScenarioGenerator
from tests.support.graph import BUSINESS, MANAGER, RATIONALE, signal_bytes
from tests.support.knowledge import PACK, load_master

pytestmark = pytest.mark.live_llm


def test_demo_001_full_graph_with_live_groq(tmp_path):
    base = load_settings()
    if not base.groq_api_key_configured:
        pytest.skip("GROQ_API_KEY not configured in backend/.env")
    settings = base.model_copy(update={"storage_dir": tmp_path / "storage"})
    pack = tmp_path / "pack"
    shutil.copytree(PACK, pack)
    db = Database.open(settings.app_db_path)
    saver, conn = open_checkpointer(settings.checkpoint_db_path)
    try:
        repos = Repositories.create(db)
        repos.reference.add_master_data(**load_master())
        embedder = SentenceTransformerEmbedder()
        sources = [KnowledgeSource(pack / "manifest.json")]
        IngestionService(repos, embedder, settings, sources).build()
        deps = GraphDeps(repos=repos, settings=settings, retrieval=RetrievalService(repos, embedder, settings, sources),
                         generator=ScenarioGenerator(GroqStructuredClient(settings), settings))
        runner = WorkflowRunner(deps, saver)
        started = time.perf_counter()
        snap = runner.start(content=signal_bytes("DEMO-001"), filename="DEMO-001.json",
                            content_type="application/json", actor_id=BUSINESS)
        to_pause = time.perf_counter() - started
        attempts = repos.generation.list_attempts(snap.run_id)
        print("LIVE_GRAPH " + json.dumps({
            "status": snap.status, "seconds_to_pause": round(to_pause, 2),
            "attempts": [(a.attempt_in_budget, a.outcome.value if a.outcome else None, a.prompt_tokens,
                          a.completion_tokens, a.llm_latency_ms) for a in attempts],
            "feasible": len(snap.values["feasible_scenario_ids"]), "scenarios": len(snap.values["scenarios"]),
            "history": [h["node"] for h in snap.values["node_history"]]}))
        if snap.status == "manual_review":  # an honest model outcome (e.g. < 2 feasible twice) is reported, not hidden
            pytest.fail(f"live run went to manual review: {snap.pending['reason_code']}")
        assert snap.status == "awaiting_approval" and to_pause < 60
        done = runner.decide(snap.run_id, actor_id=MANAGER, decision="approve",
                             scenario_id=snap.pending["feasible_scenario_ids"][0], rationale=RATIONALE)
        assert done.status == "completed" and repos.reports.get_report(snap.run_id).report["decision"]["approver_id"] == MANAGER
    finally:
        conn.close()
        db.close()
