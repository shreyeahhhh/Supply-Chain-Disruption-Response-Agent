"""T9 integration: the full graph with the real MiniLM embedder and FAISS index (scripted LLM, no network).

Checks every official case's route with real retrieval, the stale-evidence fixture, and the BRD §10/§13
target that DEMO-001 reaches the approval pause in under 60 seconds (model load excluded, as it is loaded
once per process).
"""

from __future__ import annotations

import time

import pytest

from services.embedding_service import SentenceTransformerEmbedder
from tests.support.graph import EXPECTED, MANAGER, RATIONALE, ScriptedLLM, case_entry, make_world, proposals_payload

pytestmark = pytest.mark.integration
OFFICIAL = EXPECTED["dataset_scope"]["official_mvp_cases"]


@pytest.fixture(scope="module")
def embedder():
    return SentenceTransformerEmbedder()


@pytest.fixture()
def world_for(tmp_path, embedder):
    worlds = []

    def _make(case_id):
        llm = ScriptedLLM()
        w = make_world(tmp_path / case_id, llm, embedder=embedder)
        llm.default = proposals_payload(w.picker, case_id if case_id != "DEMO-006" else "DEMO-001")
        worlds.append(w)
        return w

    yield _make
    for w in worlds:
        w.close()


@pytest.mark.parametrize("case_id", OFFICIAL)
def test_official_case_routes_with_real_retrieval(world_for, case_id):
    w = world_for(case_id)
    snap = w.start(case_id)
    assert snap.values["evidence_assessment"]["overall"] == case_entry(case_id)["evidence"]["overall"] == "evidenced"
    if case_entry(case_id)["expected_route"] == "proceed_to_manager_approval":
        assert snap.status == "awaiting_approval" and len(snap.pending["feasible_scenario_ids"]) >= 2
        done = w.runner.decide(snap.run_id, actor_id=MANAGER, decision="approve",
                               scenario_id=snap.pending["feasible_scenario_ids"][0], rationale=RATIONALE)
        assert done.status == "completed"
    else:
        assert snap.status == "manual_review"
        assert snap.pending["reason_code"] == case_entry(case_id)["expected_manual_review_reason"]
        assert len(w.llm.calls) == 2


def test_stale_evidence_with_real_retrieval_never_calls_the_model(world_for):
    w = world_for("DEMO-006")
    snap = w.start("DEMO-006")
    assert snap.pending["reason_code"] == "stale_source" and w.llm.calls == []


def test_demo_001_reaches_the_approval_pause_within_60_seconds(world_for):
    w = world_for("DEMO-001")
    started = time.perf_counter()
    snap = w.start("DEMO-001")
    elapsed = time.perf_counter() - started
    print(f"DEMO-001 to approval pause: {elapsed:.2f}s (real MiniLM, scripted LLM)")
    assert snap.status == "awaiting_approval" and elapsed < 60
