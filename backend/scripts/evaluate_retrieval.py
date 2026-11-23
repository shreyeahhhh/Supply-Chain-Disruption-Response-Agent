"""Measure retrieval quality and performance on the synthetic pack with the real embedding model.

Usage (from backend/):  python scripts/evaluate_retrieval.py [--json out.json]

Builds the production index in a temporary storage directory (never touches backend/storage),
runs the query plan of every case with a valid signal, and reports, against
data/retrieval_golden.json and data/cases/expected_outcomes.json:
hit@1, hit@3, MRR of the target section per query, and per-query assessment agreement.
Also reports model-load, embedding, build and retrieval timings and rebuild determinism.
"""

from __future__ import annotations

import argparse
import csv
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
from services.embedding_service import SentenceTransformerEmbedder  # noqa: E402
from services.ingestion_service import IngestionService, KnowledgeSource  # noqa: E402
from services.retrieval_service import RetrievalService, build_query_plan  # noqa: E402

INT = {"lead_time_days", "capacity_units", "unit_price_cents", "risk_rating", "stock_on_hand", "reorder_level",
       "demand_units", "cost_cents", "transit_days"}


def _csv(name):
    with (BACKEND / "data" / name).open(encoding="utf-8", newline="") as handle:
        return [{k: (int(v) if k in INT else (v == "1" if k == "active" else (v or None))) for k, v in r.items()}
                for r in csv.DictReader(handle)]


def evaluate() -> dict:
    golden = json.loads((BACKEND / "data" / "retrieval_golden.json").read_text(encoding="utf-8"))["targets"]
    expected = json.loads((BACKEND / "data" / "cases" / "expected_outcomes.json").read_text(encoding="utf-8"))
    master = {"users": [User(**r) for r in _csv("users.csv")], "suppliers": [Supplier(**r) for r in _csv("suppliers.csv")],
              "inventory_items": [InventoryItem(**r) for r in _csv("inventory.csv")],
              "logistics_options": [LogisticsOption(**r) for r in _csv("logistics_options.csv")]}
    sources = [KnowledgeSource(BACKEND / "knowledge_pack" / "manifest.json")]
    with tempfile.TemporaryDirectory() as tmp:
        settings = load_settings({"SUPPLY_CHAIN_STORAGE_DIR": tmp})
        db = Database.open(settings.app_db_path)
        repos = Repositories.create(db)
        repos.reference.add_master_data(**master)
        embedder = SentenceTransformerEmbedder()
        t = time.perf_counter()
        embedder._load()
        model_load_s = time.perf_counter() - t
        first = IngestionService(repos, embedder, settings, sources).build()
        second = IngestionService(repos, embedder, settings, sources).build()
        service = RetrievalService(repos, embedder, settings, sources)
        rows, per_case = [], []
        for case in expected["cases"]:
            if case["expected_route"] == "controlled_error":
                continue
            raw = json.loads((BACKEND / "data" / "cases" / case["signal_file"]).read_text(encoding="utf-8"))
            signal = DisruptionSignal.model_validate(raw)
            disruption = signal.to_disruption(run_id="1b4e28ba-2fa1-41d2-883f-0016d3cca427",
                                              source_filename=case["signal_file"], source_sha256="0" * 64,
                                              received_at=datetime.now(timezone.utc))
            plan = build_query_plan(disruption, master["suppliers"], master["inventory_items"][0],
                                    master["logistics_options"])
            t = time.perf_counter()
            outcome = service.retrieve(run_id=disruption.run_id, retrieval_round=1, queries=plan,
                                       as_of=signal.signal_date, persist=False)
            latency = time.perf_counter() - t
            agree = 0
            for result in outcome.results:
                target = golden[result.query.query_id]
                ranks = [h.rank for h in result.hits if (h.doc_id, h.version, h.section_id) ==
                         (target["doc_id"], target["version"], target["section_id"])]
                rank = ranks[0] if ranks else None
                exp = case["evidence"]["expected_assessment"][result.query.query_id]
                agree += result.status.value == exp
                rows.append({"case": case["case_id"], "role": case.get("dataset_role"), "query": result.query.query_id,
                             "target_rank": rank, "rank1": f"{result.hits[0].doc_id}/{result.hits[0].section_id}",
                             "rank1_score": result.hits[0].score, "status": result.status.value, "expected": exp})
            per_case.append({"case": case["case_id"], "overall": outcome.overall.value,
                             "expected_overall": case["evidence"]["overall"], "latency_s": round(latency, 4),
                             "assessment_agreement": f"{agree}/{len(outcome.results)}"})
        db.close()
    n = len(rows)
    return {
        "queries_evaluated": n,
        "hit_at_1": sum(r["target_rank"] == 1 for r in rows) / n,
        "hit_at_3": sum(r["target_rank"] is not None for r in rows) / n,
        "mrr": sum(1 / r["target_rank"] for r in rows if r["target_rank"]) / n,
        "assessment_agreement": sum(r["status"] == r["expected"] for r in rows) / n,
        "min_target_score": min(r["rank1_score"] for r in rows if r["target_rank"] == 1),
        "per_case": per_case,
        "rows": rows,
        "build": {"index_build_id": first.index_build_id, "chunks": first.chunk_count,
                  "chunk_lengths": first.chunk_lengths, "rebuild_identical": first.index_file_sha256 == second.index_file_sha256,
                  "timings_first_build_s": {k: round(v, 3) for k, v in first.timings_s.items()},
                  "timings_rebuild_s": {k: round(v, 3) for k, v in second.timings_s.items()}},
        "model_load_s": round(model_load_s, 3),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    result = evaluate()
    text = json.dumps(result, indent=2)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
