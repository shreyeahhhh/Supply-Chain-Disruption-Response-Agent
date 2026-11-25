"""Graph test harness: a real database, the real T5/T6/T7 services, a deterministic embedder and a
scripted LLM in place of the Groq HTTP client (no network).

The scripted LLM implements only ``complete_json`` (the ``GroqStructuredClient`` contract used by
``ScenarioGenerator``), so the real eligibility filtering, strict wire schema, post-validation,
re-ask, T6 validation and comparison all run unchanged.
"""

from __future__ import annotations

import copy
import json
import shutil
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from config.settings import load_settings
from graph.deps import GraphDeps
from graph.runner import WorkflowRunner
from persistence.checkpointer import open_checkpointer
from persistence.database import Database
from persistence.repositories import Repositories
from services.ingestion_service import IngestionService, KnowledgeSource
from services.llm_service import LlmCallResult
from services.retrieval_service import RetrievalService
from services.scenario_generator import ScenarioGenerator
from tests.support.knowledge import BACKEND, PACK, FakeEmbedder, load_master

CASES = BACKEND / "data" / "cases"
EXPECTED = json.loads((CASES / "expected_outcomes.json").read_text(encoding="utf-8"))
MANAGER, MANAGER_B_INACTIVE, EXPERT, BUSINESS, ADMIN = "U-MGR-01", "U-MGR-02", "U-EXP-01", "U-BIZ-01", "U-ADM-01"
SENTINEL_KEY = "gsk_GRAPH_SENTINEL_DO_NOT_LEAK_00000000000000000000"
RATIONALE = "Reviewed the ranked feasible options and evidence."


def case_entry(case_id: str) -> dict:
    return next(c for c in EXPECTED["cases"] if c["case_id"] == case_id)


def signal_bytes(case_id: str, *, reference: str | None = None, **changes) -> bytes:
    """The official signal for ``case_id``; ``reference`` submits the same signal under another case reference
    (a case reference may have only one active or completed run, migration 0003)."""
    raw = json.loads((CASES / case_entry(case_id)["signal_file"]).read_text(encoding="utf-8"))
    raw.update(changes)
    if reference is not None:
        raw["case_id"] = reference
    return json.dumps(raw).encode("utf-8")


# ---- scripted LLM -------------------------------------------------------------------------------
class ScriptedLLM:
    """Each script item is a payload dict, a callable(schema, messages) -> payload, or an exception."""

    model = "openai/gpt-oss-120b"

    def __init__(self, script: list[Any] | None = None, *, default: Any = None):
        self.script = list(script or [])
        self.default = default
        self.calls: list[dict] = []

    def complete_json(self, messages, schema, *, schema_name, deadline) -> LlmCallResult:
        self.calls.append({"messages": messages, "schema": schema})
        item = self.script.pop(0) if self.script else self.default
        if item is None:
            raise AssertionError("unexpected LLM call")
        if isinstance(item, BaseException):
            raise item
        payload = item(schema, messages) if callable(item) else item
        content = json.dumps(payload)
        return LlmCallResult(content=content, parsed=json.loads(content), model=self.model, prompt_tokens=3500,
                             completion_tokens=1500, total_tokens=5000, request_latency_ms=5, total_latency_ms=5,
                             rate_limit_headers={"x-ratelimit-limit-tokens": "8000"}, prompt_tokens_estimate=4000)


def _enum(schema: dict, name: str) -> list[str]:
    defs = schema["$defs"]
    if name == "chunk":
        return defs["chunk_refs"]["items"]["enum"]
    return defs["action"]["properties"][name]["enum"]


@dataclass
class ChunkPicker:
    """Picks schema-offered chunk ids that carry the tag an action needs (like a well-behaved model)."""

    repos: Callable[[], Repositories]  # looked up on every call, so it survives a simulated restart

    def pick(self, schema: dict, tag: str, *, supplier: str | None = None, mode: str | None = None) -> str:
        offered = _enum(schema, "chunk")
        tags = self.repos().knowledge.get_chunk_tags(offered)
        for cid in offered:
            for t in tags[cid]:
                if t["tag"] != tag:
                    continue
                if supplier and t["scope_supplier_ids"] is not None and supplier not in t["scope_supplier_ids"]:
                    continue
                if mode and t["scope_modes"] is not None and mode not in t["scope_modes"]:
                    continue
                return cid
        raise AssertionError(f"no offered chunk carries {tag}")


MODES = {"LOG-AIR-01": "air", "LOG-ROAD-01": "road", "LOG-SEA-01": "sea"}
EXTRA = {"DEMO-005": [{"use_on_hand_units": 200, "actions": [
    {"supplier_id": "SUP-BRIGHTON", "item_id": "ITEM-VALVE-200", "quantity": 500, "logistics_option_id": "LOG-AIR-01"},
    {"supplier_id": "SUP-CALDERA", "item_id": "ITEM-VALVE-200", "quantity": 100, "logistics_option_id": "LOG-ROAD-01"}]}]}


def proposals_payload(picker: ChunkPicker, case_id: str, *, names: list[str] | None = None,
                      extra: list[dict] | None = None, affected: str = "SUP-AURORA") -> Callable:
    """Payload builder from the documented golden proposals (only IDs the schema offers), plus extras."""
    entry = case_entry(case_id)

    def build(schema, _messages):
        suppliers, options = set(_enum(schema, "supplier_id")), set(_enum(schema, "logistics_option_id"))
        chosen = [(n, g["proposal"]) for n, g in entry["golden_scenarios"].items() if not names or n in names]
        chosen += [(f"X{i}", p) for i, p in enumerate(extra if extra is not None else EXTRA.get(case_id, []))]
        out = []
        for key, p in chosen:
            if any(a["supplier_id"] not in suppliers or a["logistics_option_id"] not in options for a in p["actions"]):
                continue
            actions = []
            for a in p["actions"]:
                refs = []
                if a["supplier_id"] != affected:
                    refs.append(picker.pick(schema, "alternate_supplier_sourcing", supplier=a["supplier_id"]))
                mode = MODES[a["logistics_option_id"]]
                refs.append(picker.pick(schema, "expedited_air_freight" if mode == "air" else "standard_freight",
                                        mode=mode))
                actions.append({**a, "evidence_refs": refs})
            on_hand = p["use_on_hand_units"]
            out.append({"proposal_key": key, "title": f"{case_id} {key}", "use_on_hand_units": on_hand,
                        "on_hand_evidence_refs": [picker.pick(schema, "use_on_hand_inventory")] if on_hand else [],
                        "actions": actions, "assumptions": [{"text": "Carrier capacity is available.", "evidence_refs": []}],
                        "trade_offs": [], "risk_narrative": "Synthetic narrative (display only)."})
        return {"scenarios": out}

    return build


# ---- world ---------------------------------------------------------------------------------------
class TickingClock:
    def __init__(self):
        self.t = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        self.t += timedelta(seconds=1)
        return self.t


@dataclass
class World:
    root: Path
    llm: ScriptedLLM
    pack_manifest: Path
    master: dict = field(default_factory=load_master)
    settings: Any = None
    db: Database | None = None
    repos: Repositories | None = None
    saver_conn: sqlite3.Connection | None = None
    runner: WorkflowRunner | None = None
    embedder: FakeEmbedder = field(default_factory=FakeEmbedder)
    env: dict = field(default_factory=dict)

    def open(self) -> "World":
        self.settings = load_settings({"SUPPLY_CHAIN_STORAGE_DIR": str(self.root / "storage"),
                                       "GROQ_API_KEY": SENTINEL_KEY, **self.env})
        self.db = Database.open(self.settings.app_db_path)
        self.repos = Repositories.create(self.db)
        saver, self.saver_conn = open_checkpointer(self.settings.checkpoint_db_path)
        sources = [KnowledgeSource(self.pack_manifest)]
        retrieval = RetrievalService(self.repos, self.embedder, self.settings, sources)
        deps = GraphDeps(repos=self.repos, settings=self.settings, retrieval=retrieval,
                         generator=ScenarioGenerator(self.llm, self.settings), clock=TickingClock())
        self.runner = WorkflowRunner(deps, saver)
        return self

    def close(self) -> None:
        if self.saver_conn is not None:
            self.saver_conn.close()
        if self.db is not None:
            self.db.close()
        self.saver_conn = self.db = None

    def restart(self) -> "World":
        """Simulate a process restart: close every connection, reopen DB, checkpointer and graph on the same files."""
        self.close()
        return self.open()

    def ingest(self) -> None:
        IngestionService(self.repos, self.embedder, self.settings, [KnowledgeSource(self.pack_manifest)]).build()

    @property
    def picker(self) -> ChunkPicker:
        return ChunkPicker(lambda: self.repos)

    def start(self, case_id: str = "DEMO-001", *, actor: str = BUSINESS, content: bytes | None = None,
              filename: str | None = None, content_type: str = "application/json", **changes):
        return self.runner.start(content=content if content is not None else signal_bytes(case_id, **changes),
                                 filename=filename or f"{case_id}.json", content_type=content_type, actor_id=actor)

    def count(self, table: str, run_id: str | None = None) -> int:
        conn = sqlite3.connect(self.settings.app_db_path)
        try:
            if run_id is None:
                return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            if table in {"scenario_actions", "constraint_results", "evidence_checks", "scenario_evidence"}:
                return conn.execute(f"SELECT COUNT(*) FROM {table} WHERE scenario_id LIKE ?", (run_id + ":%",)).fetchone()[0]
            return conn.execute(f"SELECT COUNT(*) FROM {table} WHERE run_id = ?", (run_id,)).fetchone()[0]
        finally:
            conn.close()


def make_world(tmp_path: Path, llm: ScriptedLLM | None = None, *, master: dict | None = None,
               pack: Path | None = None, env: dict | None = None, embedder=None) -> World:
    pack_dir = tmp_path / "pack"
    shutil.copytree(pack or PACK, pack_dir)
    world = World(root=tmp_path, llm=llm or ScriptedLLM(), pack_manifest=pack_dir / "manifest.json",
                  env=env or {})
    if master is not None:
        world.master = master
    if embedder is not None:
        world.embedder = embedder
    world.open()
    world.repos.reference.add_master_data(**world.master)
    world.ingest()
    return world


def add_corrected_sop(manifest_path: Path, review_due: str = "2027-12-31") -> None:
    """Approve SOP-DISR-001 v2 (same sections and tags, later review date) in a copied pack, rendering its PDF
    with the project's deterministic builder (scripts/build_knowledge_pack.py) and updating checksums.json."""
    import importlib.util

    pack = manifest_path.parent
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    v1 = next(d for d in data["documents"] if d["doc_id"] == "SOP-DISR-001" and d["version"] == 1)
    v2 = copy.deepcopy(v1)
    v2.update({"version": 2, "review_due_date": review_due, "pdf_file": "SOP-DISR-001_v2.pdf",
               "approval_date": "2026-01-25"})  # effective 2026-02-01, so valid on the DEMO-006 date
    data["documents"].append(v2)
    manifest_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    spec = importlib.util.spec_from_file_location("build_knowledge_pack", BACKEND / "scripts" / "build_knowledge_pack.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    checksums = builder.build(pack)
    (pack / "checksums.json").write_text(json.dumps(checksums, indent=2) + "\n", encoding="utf-8")
