"""Offline model comparison (plan §5.4): openai/gpt-oss-120b vs openai/gpt-oss-20b on DEMO-001.

Usage (from backend/):  python scripts/benchmark_llm.py --runs 3 [--json out.json]

Measurement only: the runtime model stays GROQ_MODEL (default openai/gpt-oss-120b); nothing switches
automatically. Calls are paced by the client's token-window pre-flight (8,000 tokens/minute account).
Prints latency, token usage, schema/post-validation result and T6 feasibility per run. Never prints the key.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from config.settings import load_settings  # noqa: E402
from models.domain import InventoryItem, LogisticsOption, Supplier, User  # noqa: E402
from models.signal import DisruptionSignal  # noqa: E402
from persistence.database import Database  # noqa: E402
from persistence.repositories import Repositories  # noqa: E402
from services.case_context import CaseContext  # noqa: E402
from services.embedding_service import SentenceTransformerEmbedder  # noqa: E402
from services.errors import GenerationError  # noqa: E402
from services.evidence_validator import EvidenceIndex  # noqa: E402
from services.ingestion_service import IngestionService, KnowledgeSource  # noqa: E402
from services.llm_service import GroqStructuredClient, parse_duration_s  # noqa: E402
from services.retrieval_service import RetrievalService, build_query_plan  # noqa: E402
from services.scenario_generator import ScenarioGenerator  # noqa: E402
from services.validation_service import validate_scenario  # noqa: E402

import csv  # noqa: E402

INT = {"lead_time_days", "capacity_units", "unit_price_cents", "risk_rating", "stock_on_hand", "reorder_level",
       "demand_units", "cost_cents", "transit_days"}


def _csv(name):
    with (BACKEND / "data" / name).open(encoding="utf-8", newline="") as h:
        return [{k: (int(v) if k in INT else (v == "1" if k == "active" else (v or None))) for k, v in r.items()}
                for r in csv.DictReader(h)]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--models", nargs="+", default=["openai/gpt-oss-120b", "openai/gpt-oss-20b"])
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    base = load_settings()
    if not base.groq_api_key_configured:
        print("GROQ_API_KEY not configured", file=sys.stderr)
        return 1
    master = {"users": [User(**r) for r in _csv("users.csv")], "suppliers": [Supplier(**r) for r in _csv("suppliers.csv")],
              "inventory_items": [InventoryItem(**r) for r in _csv("inventory.csv")],
              "logistics_options": [LogisticsOption(**r) for r in _csv("logistics_options.csv")]}
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        settings = base.model_copy(update={"storage_dir": Path(tmp)})
        db = Database.open(settings.app_db_path)
        repos = Repositories.create(db)
        repos.reference.add_master_data(**master)
        embedder = SentenceTransformerEmbedder()
        sources = [KnowledgeSource(BACKEND / "knowledge_pack" / "manifest.json")]
        IngestionService(repos, embedder, settings, sources).build()
        raw = json.loads((BACKEND / "data" / "cases" / "DEMO-001_normal.json").read_text(encoding="utf-8"))
        d = DisruptionSignal.model_validate(raw).to_disruption(run_id="1b4e28ba-2fa1-41d2-883f-0016d3cca427",
                                                               source_filename="x", source_sha256="0" * 64,
                                                               received_at=datetime.now(timezone.utc))
        ctx = CaseContext(d, master["inventory_items"][0], {s.supplier_id: s for s in master["suppliers"]},
                          {o.option_id: o for o in master["logistics_options"]})
        outcome = RetrievalService(repos, embedder, settings, sources).retrieve(
            run_id=d.run_id, retrieval_round=1, as_of=d.signal_date, persist=False,
            queries=build_query_plan(d, master["suppliers"], master["inventory_items"][0], master["logistics_options"]))
        evidence = EvidenceIndex.from_retrieval(outcome)
        shared_headers: dict = {}
        last_call_end = time.perf_counter()
        for model in args.models:
            model_settings = settings.model_copy(update={"groq_model": model})
            llm = GroqStructuredClient(model_settings)
            llm.last_rate_headers = shared_headers  # same account token window across models
            generator = ScenarioGenerator(llm, model_settings)
            for run in range(args.runs):
                # Pace like independent runs: wait for the observed token window to refill fully.
                reset = parse_duration_s(shared_headers.get("x-ratelimit-reset-tokens"))
                if reset and results:
                    time.sleep(max(reset - (time.perf_counter() - last_call_end), 0.0))
                row = {"model": model, "run": run + 1}
                started = time.perf_counter()
                try:
                    res = generator.generate(ctx, outcome, budget_seq=1, attempt_in_budget=1)
                    v = [validate_scenario(f"b{i}", p, ctx, evidence) for i, p in enumerate(res.proposals)]
                    row.update(ok=True, scenarios=len(res.proposals), feasible=sum(x.feasible for x in v),
                               reasks=res.reasks, prompt_tokens=res.llm.prompt_tokens,
                               completion_tokens=res.llm.completion_tokens,
                               request_latency_ms=res.llm.request_latency_ms, wait_ms=res.llm.rate_limit_wait_ms,
                               http_429=res.llm.rate_limit_429_count)
                except GenerationError as exc:
                    row.update(ok=False, error=type(exc).__name__, reason=getattr(exc, "manual_review_reason", None),
                               detail=str(exc)[:200])
                row["wall_s"] = round(time.perf_counter() - started, 2)
                shared_headers = dict(llm.last_rate_headers)
                last_call_end = time.perf_counter()
                results.append(row)
                print(json.dumps(row), flush=True)
        db.close()
    if args.json:
        args.json.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
