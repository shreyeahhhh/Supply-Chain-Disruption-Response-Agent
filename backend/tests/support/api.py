"""HTTP test harness: the real FastAPI app (lifespan, routers, identity, error handlers) over a temporary
database, with the deterministic embedder and the scripted LLM injected through ``create_app``."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from fastapi.testclient import TestClient

from config.settings import load_settings
from main import create_app
from services.ingestion_service import IngestionService, KnowledgeSource
from tests.support.graph import SENTINEL_KEY, ChunkPicker, ScriptedLLM, case_entry, signal_bytes
from tests.support.knowledge import PACK, FakeEmbedder, load_master

USERS = {"business": "U-BIZ-01", "manager": "U-MGR-01", "manager_inactive": "U-MGR-02", "expert": "U-EXP-01",
         "admin": "U-ADM-01", "compliance": "U-CMP-01"}


@dataclass
class Api:
    client: TestClient
    llm: ScriptedLLM
    pack_manifest: Path
    embedder: FakeEmbedder
    settings: object = None

    @property
    def app(self):
        return self.client.app

    @property
    def repos(self):
        return self.app.state.repos

    @property
    def picker(self) -> ChunkPicker:
        return ChunkPicker(lambda: self.app.state.repos)

    def as_(self, who: str) -> dict:
        return {"X-User-Id": USERS.get(who, who)}

    def submit(self, case_id: str = "DEMO-001", *, who: str = "business", content: bytes | None = None,
               filename: str | None = None, content_type: str = "application/json", **changes):
        body = content if content is not None else signal_bytes(case_id, **changes)
        return self.client.post("/cases", headers=self.as_(who),
                                files={"file": (filename or f"{case_id}.json", body, content_type)})

    def get(self, path: str, who: str = "business", **kw):
        return self.client.get(path, headers=self.as_(who), **kw)

    def post(self, path: str, json: dict, who: str = "manager"):
        return self.client.post(path, headers=self.as_(who), json=json)

    def ingest(self) -> None:
        IngestionService(self.repos, self.embedder, self.app.state.settings,
                         [KnowledgeSource(self.pack_manifest)],
                         drafts_dir=self.app.state.settings.knowledge_drafts_dir).build()

    def close(self) -> None:
        self.client.__exit__(None, None, None)

    def restart(self) -> "Api":
        """Stop the application (lifespan exit closes DB and checkpointer) and start a new one on the same files."""
        self.close()
        app = create_app(self.settings, embedder=self.embedder, llm=self.llm, knowledge_manifests=[self.pack_manifest])
        self.client = TestClient(app, raise_server_exceptions=False)
        self.client.__enter__()
        return self


def make_api(tmp_path: Path, llm: ScriptedLLM | None = None, *, env: dict | None = None, seed: bool = True,
             ingest: bool = True, embedder=None) -> Api:
    pack_dir = tmp_path / "pack"
    shutil.copytree(PACK, pack_dir)
    settings = load_settings({"SUPPLY_CHAIN_STORAGE_DIR": str(tmp_path / "storage"), "GROQ_API_KEY": SENTINEL_KEY,
                              **(env or {})})
    embedder = embedder or FakeEmbedder()
    llm = llm or ScriptedLLM()
    app = create_app(settings, embedder=embedder, llm=llm, knowledge_manifests=[pack_dir / "manifest.json"])
    client = TestClient(app, raise_server_exceptions=False)
    client.__enter__()  # run the lifespan (open DB, checkpointer, services)
    api = Api(client, llm, pack_dir / "manifest.json", embedder, settings)
    if seed:
        api.repos.reference.add_master_data(**load_master())
    if seed and ingest:
        api.ingest()
    return api


__all__ = ["Api", "USERS", "case_entry", "make_api"]
