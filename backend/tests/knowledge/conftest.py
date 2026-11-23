from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pytest

from config.settings import load_settings
from models.signal import DisruptionSignal
from persistence.database import Database
from persistence.repositories import Repositories
from services.ingestion_service import IngestionService, KnowledgeSource
from services.retrieval_service import RetrievalService, build_query_plan
from tests.support.knowledge import BACKEND, FIXTURES, PACK, FakeEmbedder, load_master

RUN = "1b4e28ba-2fa1-41d2-883f-0016d3cca427"
BUILT_AT = datetime(2026, 11, 20, tzinfo=timezone.utc)


@dataclass
class Env:
    settings: object
    db: Database
    repos: Repositories
    master: dict
    embedder: FakeEmbedder

    def ingest(self, *manifests: Path, allow_test_only=False, **kw):
        sources = [KnowledgeSource(m) for m in (manifests or (PACK / "manifest.json",))]
        return IngestionService(self.repos, self.embedder, self.settings, sources,
                                allow_test_only=allow_test_only).build(built_at=BUILT_AT, **kw)

    def retriever(self, *manifests: Path, allow_test_only=False, embedder=None, settings=None):
        sources = [KnowledgeSource(m) for m in (manifests or (PACK / "manifest.json",))]
        return RetrievalService(self.repos, embedder or self.embedder, settings or self.settings, sources,
                                allow_test_only=allow_test_only)

    def case(self, name: str):
        raw = json.loads((BACKEND / "data" / "cases" / name).read_text(encoding="utf-8"))
        signal = DisruptionSignal.model_validate(raw)
        disruption = signal.to_disruption(run_id=RUN, source_filename=name, source_sha256="a" * 64,
                                          received_at=BUILT_AT)
        return signal, disruption

    def plan(self, disruption, *, suppliers=None, item=None, options=None):
        return build_query_plan(disruption, suppliers if suppliers is not None else self.master["suppliers"],
                                item or self.master["inventory_items"][0],
                                options if options is not None else self.master["logistics_options"])


@pytest.fixture()
def env(tmp_path) -> Env:
    settings = load_settings({"SUPPLY_CHAIN_STORAGE_DIR": str(tmp_path / "storage")})
    db = Database.open(settings.app_db_path)
    repos = Repositories.create(db)
    master = load_master()
    repos.reference.add_master_data(**master)
    yield Env(settings, db, repos, master, FakeEmbedder())
    db.close()


@pytest.fixture()
def pack_manifest_path() -> Path:
    return PACK / "manifest.json"


@pytest.fixture()
def fixture_manifest_path() -> Path:
    return FIXTURES / "manifest.json"
