"""T6 validation fed by REAL T5 retrieval (pytest -m integration): golden proposals cite the
chunks actually retrieved for the case, and feasibility must match the documented outcomes."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from config.settings import load_settings
from models.domain import Disruption
from models.signal import DisruptionSignal
from persistence.database import Database
from persistence.repositories import Repositories
from services.case_context import CaseContext
from services.embedding_service import SentenceTransformerEmbedder
from services.evidence_validator import EvidenceIndex
from services.ingestion_service import IngestionService, KnowledgeSource
from services.retrieval_service import RetrievalService, build_query_plan
from services.scenario_calculator import ActionInput, ProposalInput
from services.validation_service import validate_scenario
from tests.support.knowledge import BACKEND, PACK, load_master

pytestmark = pytest.mark.integration
RUN = "1b4e28ba-2fa1-41d2-883f-0016d3cca427"
EXPECTED = json.loads((BACKEND / "data" / "cases" / "expected_outcomes.json").read_text(encoding="utf-8"))
OFFICIAL = [c for c in EXPECTED["cases"] if c["case_id"] in EXPECTED["dataset_scope"]["official_mvp_cases"]]


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    settings = load_settings({"SUPPLY_CHAIN_STORAGE_DIR": str(tmp_path_factory.mktemp("t6"))})
    db = Database.open(settings.app_db_path)
    repos = Repositories.create(db)
    master = load_master()
    repos.reference.add_master_data(**master)
    embedder = SentenceTransformerEmbedder()
    sources = [KnowledgeSource(PACK / "manifest.json")]
    IngestionService(repos, embedder, settings, sources).build()
    yield master, RetrievalService(repos, embedder, settings, sources)
    db.close()


def _ctx(master, case, **changes) -> CaseContext:
    raw = json.loads((BACKEND / "data" / "cases" / case["signal_file"]).read_text(encoding="utf-8"))
    d = DisruptionSignal.model_validate(raw).to_disruption(run_id=RUN, source_filename="x", source_sha256="0" * 64,
                                                           received_at=datetime(2026, 11, 30, tzinfo=timezone.utc))
    if changes:
        d = Disruption.model_validate({**d.model_dump(), **changes})
    return CaseContext(d, master["inventory_items"][0], {s.supplier_id: s for s in master["suppliers"]},
                       {o.option_id: o for o in master["logistics_options"]})


def _retrieve(master, service, ctx):
    plan = build_query_plan(ctx.disruption, list(ctx.suppliers.values()), ctx.item, list(ctx.logistics_options.values()))
    outcome = service.retrieve(run_id=RUN, retrieval_round=1, queries=plan, as_of=ctx.disruption.signal_date,
                               persist=False)
    top = {r.query.query_id: r.hits[0].chunk_id for r in outcome.results}
    return outcome, top


def _cite(entry, top) -> ProposalInput:
    p = entry["proposal"]
    actions = tuple(ActionInput(a["supplier_id"], a["item_id"], a["quantity"], a["logistics_option_id"],
                                (top["Q-ALT"], top["Q-AIR"] if a["logistics_option_id"] == "LOG-AIR-01" else top["Q-STD"]))
                    for a in p["actions"])
    return ProposalInput(p["use_on_hand_units"], actions, on_hand_evidence_refs=(top["Q-INV"],))


@pytest.mark.parametrize("case", OFFICIAL, ids=[c["case_id"] for c in OFFICIAL])
def test_official_case_outcomes_with_real_retrieval(env, case):
    master, service = env
    ctx = _ctx(master, case)
    outcome, top = _retrieve(master, service, ctx)
    evidence = EvidenceIndex.from_retrieval(outcome)
    feasible = []
    for name, entry in case["golden_scenarios"].items():
        v = validate_scenario(name, _cite(entry, top), ctx, evidence)
        assert v.feasible == entry["expected"]["feasible"], name
        assert v.evidence.evidence_supported == entry["expected"]["evidence_supported"], name
        if v.feasible:
            feasible.append(name)
    assert feasible == case["expected_feasible_golden"]


@pytest.mark.parametrize("severity", ["low", "medium"])
def test_air_rejected_for_low_medium_with_real_retrieval(env, severity):
    master, service = env
    case = OFFICIAL[0]
    ctx = _ctx(master, case, severity=severity)
    outcome, top = _retrieve(master, service, ctx)
    evidence = EvidenceIndex.from_retrieval(outcome)
    g2 = validate_scenario("G2", _cite(case["golden_scenarios"]["G2"], top), ctx, evidence)
    g1 = validate_scenario("G1", _cite(case["golden_scenarios"]["G1"], top), ctx, evidence)
    assert g1.feasible and not g2.feasible
    assert all(c.passed for c in g2.checks)


def test_stale_evidence_supports_nothing(env):
    master, service = env
    stale_case = next(c for c in EXPECTED["cases"] if c["case_id"] == "DEMO-006")
    ctx = _ctx(master, stale_case)
    outcome, top = _retrieve(master, service, ctx)
    evidence = EvidenceIndex.from_retrieval(outcome)
    v = validate_scenario("G1", _cite(OFFICIAL[0]["golden_scenarios"]["G1"], top), ctx, evidence)
    assert all(c.passed for c in v.checks) and not v.evidence.evidence_supported and not v.feasible
