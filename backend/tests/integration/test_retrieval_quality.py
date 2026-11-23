"""Retrieval quality and behaviour with the REAL embedding model (pytest -m integration).

Quality is measured against documented golden targets (data/retrieval_golden.json) and the
documented per-query assessments (data/cases/expected_outcomes.json), not merely against the
presence of a document in the index.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import numpy as np
import pytest

from config.settings import load_settings
from models.signal import DisruptionSignal
from persistence.database import Database
from persistence.repositories import Repositories
from services.embedding_service import SentenceTransformerEmbedder
from services.ingestion_service import IngestionService, KnowledgeSource
from services.retrieval_service import RetrievalService, build_query_plan
from tests.support.knowledge import BACKEND, FIXTURES, PACK, load_master

pytestmark = pytest.mark.integration
RUN = "1b4e28ba-2fa1-41d2-883f-0016d3cca427"
GOLDEN = json.loads((BACKEND / "data" / "retrieval_golden.json").read_text(encoding="utf-8"))["targets"]
EXPECTED = json.loads((BACKEND / "data" / "cases" / "expected_outcomes.json").read_text(encoding="utf-8"))
CASES = [c for c in EXPECTED["cases"] if c["expected_route"] != "controlled_error"]


@pytest.fixture(scope="module")
def embedder():
    return SentenceTransformerEmbedder()


def _env(tmp_path, embedder, manifests, allow_test_only=False):
    settings = load_settings({"SUPPLY_CHAIN_STORAGE_DIR": str(tmp_path)})
    db = Database.open(settings.app_db_path)
    repos = Repositories.create(db)
    master = load_master()
    repos.reference.add_master_data(**master)
    sources = [KnowledgeSource(m) for m in manifests]
    report = IngestionService(repos, embedder, settings, sources, allow_test_only=allow_test_only).build()
    service = RetrievalService(repos, embedder, settings, sources, allow_test_only=allow_test_only)
    return db, repos, master, service, report, settings, sources


@pytest.fixture(scope="module")
def production(tmp_path_factory, embedder):
    env = _env(tmp_path_factory.mktemp("prod"), embedder, [PACK / "manifest.json"])
    yield env
    env[0].close()


def _outcome(service, master, case):
    raw = json.loads((BACKEND / "data" / "cases" / case["signal_file"]).read_text(encoding="utf-8"))
    signal = DisruptionSignal.model_validate(raw)
    disruption = signal.to_disruption(run_id=RUN, source_filename=case["signal_file"], source_sha256="0" * 64,
                                      received_at=datetime(2026, 11, 30, tzinfo=timezone.utc))
    plan = build_query_plan(disruption, master["suppliers"], master["inventory_items"][0], master["logistics_options"])
    return service.retrieve(run_id=RUN, retrieval_round=1, queries=plan, as_of=signal.signal_date, persist=False)


def test_embeddings_are_384d_normalised(embedder):
    vectors = embedder.encode(["approved supplier list", "air freight transit time"])
    assert vectors.shape == (2, 384) and np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-5)


@pytest.mark.parametrize("case", CASES, ids=[c["case_id"] for c in CASES])
def test_golden_target_is_rank_one_and_assessments_match(production, case):
    _, _, master, service, _, _, _ = production
    outcome = _outcome(service, master, case)
    for result in outcome.results:
        target = GOLDEN[result.query.query_id]
        top = result.hits[0]
        assert (top.doc_id, top.version, top.section_id) == (target["doc_id"], target["version"],
                                                             target["section_id"]), result.query.query_id
        assert any(t["tag"] == target["tag"] for t in top.tags)
        assert len(result.hits) == 3
        assert result.status.value == case["evidence"]["expected_assessment"][result.query.query_id]
    assert outcome.overall.value == case["evidence"]["overall"]


def test_rebuild_with_real_model_is_byte_identical(production, embedder):
    _, repos, _, _, report, settings, sources = production
    again = IngestionService(repos, embedder, settings, sources).build()
    assert again.index_build_id == report.index_build_id
    assert again.index_file_sha256 == report.index_file_sha256


def test_injection_fixture_does_not_change_outcomes(tmp_path, embedder, production):
    _, _, master, prod_service, _, _, _ = production
    db, _, _, service, _, _, _ = _env(tmp_path, embedder, [PACK / "manifest.json", FIXTURES / "manifest.json"],
                                      allow_test_only=True)
    try:
        case = next(c for c in CASES if c["case_id"] == "DEMO-001")
        base = _outcome(prod_service, master, case)
        mixed = _outcome(service, master, case)
        for a, b in zip(base.results, mixed.results):
            if a.query.doc_type.value == "contract":
                # The stale fixture contract CTR-DUNMORE-2025 may now rank in the contract pool: it must be
                # flagged, never used. Nothing about it can be "usable" on 2026-12-01.
                assert all(h.status != "usable" for h in b.hits if h.doc_id == "CTR-DUNMORE-2025")
                continue
            assert (b.hits[0].doc_id, b.hits[0].section_id) == (a.hits[0].doc_id, a.hits[0].section_id)
            assert b.status == a.status
            assert all(h.tags == [] for h in b.hits if h.doc_id == "NOTICE-INJ-001")
    finally:
        db.close()
