"""LIVE Groq tests (pytest -m live_llm -s). Require GROQ_API_KEY in backend/.env.

One shared client is used so the pre-flight sees the real token window between calls (the
account limit is 8,000 tokens/minute). Each test prints one ``LIVE_METRIC`` JSON line with model,
token usage, latency and rate-limit headers (never the key).
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import groq
import pytest

from config.settings import load_settings
from models.signal import DisruptionSignal
from persistence.database import Database
from persistence.repositories import Repositories
from services.case_context import CaseContext
from services.embedding_service import SentenceTransformerEmbedder
from services.errors import GenerationPreconditionError
from services.evidence_validator import EvidenceIndex
from services.ingestion_service import IngestionService, KnowledgeSource
from services.llm_service import GroqStructuredClient, parse_duration_s
from services.retrieval_service import RetrievalService, build_query_plan
from services.scenario_generator import ScenarioGenerator
from services.validation_service import NextStep, next_step, validate_scenario
from tests.support.knowledge import BACKEND, PACK, load_master

pytestmark = pytest.mark.live_llm
RUN = "1b4e28ba-2fa1-41d2-883f-0016d3cca427"


@pytest.fixture(scope="module")
def live(tmp_path_factory):
    base = load_settings()
    if not base.groq_api_key_configured:
        pytest.skip("GROQ_API_KEY not configured in backend/.env")
    settings = base.model_copy(update={"storage_dir": tmp_path_factory.mktemp("live")})
    db = Database.open(settings.app_db_path)
    repos = Repositories.create(db)
    master = load_master()
    repos.reference.add_master_data(**master)
    embedder = SentenceTransformerEmbedder()
    sources = [KnowledgeSource(PACK / "manifest.json")]
    IngestionService(repos, embedder, settings, sources).build()
    llm = GroqStructuredClient(settings)
    yield {"settings": settings, "master": master, "retrieval": RetrievalService(repos, embedder, settings, sources),
           "llm": llm, "generator": ScenarioGenerator(llm, settings)}
    db.close()


@pytest.fixture(autouse=True)
def _pace_between_cases(request):
    """Test-only pacing: cases run back to back on one 8,000 TPM account, while a real run makes one
    generation call. Before each case, wait for the observed token window to refill (aged reset-tokens),
    so each case starts like an independent run. The client's own pre-flight is still exercised."""
    if "live" not in request.fixturenames:
        return
    llm = request.getfixturevalue("live")["llm"]
    reset = parse_duration_s(llm.last_rate_headers.get("x-ratelimit-reset-tokens"))
    if reset:
        wait = max(reset - (time.monotonic() - llm._headers_at), 0.0)
        if wait > 0:
            print(f"LIVE_PACING wait_s={wait:.1f}")
            time.sleep(wait)


def _case(live, case_file, **changes):
    raw = json.loads((BACKEND / "data" / "cases" / case_file).read_text(encoding="utf-8"))
    raw.update(changes)
    d = DisruptionSignal.model_validate(raw).to_disruption(run_id=RUN, source_filename=case_file,
                                                           source_sha256="0" * 64,
                                                           received_at=datetime.now(timezone.utc))
    m = live["master"]
    ctx = CaseContext(d, m["inventory_items"][0], {s.supplier_id: s for s in m["suppliers"]},
                      {o.option_id: o for o in m["logistics_options"]})
    outcome = live["retrieval"].retrieve(run_id=RUN, retrieval_round=1, persist=False, as_of=d.signal_date,
                                         queries=build_query_plan(d, m["suppliers"], m["inventory_items"][0],
                                                                  m["logistics_options"]))
    return ctx, outcome


def _generate_and_validate(live, ctx, outcome, label):
    try:
        result = live["generator"].generate(ctx, outcome, budget_seq=1, attempt_in_budget=1)
    except Exception as exc:  # print diagnostics (rate-limit headers only), then fail
        print("LIVE_ERROR " + json.dumps({"case": label, "error": type(exc).__name__, "message": str(exc)[:300],
                                          "diagnostics": getattr(exc, "diagnostics", {})}, default=str))
        raise
    evidence = EvidenceIndex.from_retrieval(outcome)
    validations = [validate_scenario(f"{label}-s{i}", p, ctx, evidence) for i, p in enumerate(result.proposals)]
    llm = result.llm
    print("LIVE_METRIC " + json.dumps({
        "case": label, "model": llm.model, "prompt_tokens": llm.prompt_tokens, "prompt_estimate": llm.prompt_tokens_estimate,
        "completion_tokens": llm.completion_tokens, "request_latency_ms": llm.request_latency_ms,
        "total_latency_ms": llm.total_latency_ms, "rate_limit_429": llm.rate_limit_429_count,
        "rate_limit_wait_ms": llm.rate_limit_wait_ms, "reasks": result.reasks, "scenarios": len(result.proposals),
        "proposals": [[(a.supplier_id, a.quantity, a.logistics_option_id) for a in p.actions] + [("on_hand", p.use_on_hand_units)]
                      for p in result.proposals],
        "t6": [{"feasible": v.feasible, "failed": [c.check.value for c in v.checks if not c.passed],
                "evidence_supported": v.evidence.evidence_supported} for v in validations],
        "rate_headers": llm.rate_limit_headers}))
    assert llm.model == live["settings"].groq_model == "openai/gpt-oss-120b"
    assert 2 <= len(result.proposals) <= 4
    return result, validations


def test_model_is_available(live):
    client = groq.Groq(api_key=live["settings"].groq_api_key.get_secret_value(), max_retries=0, timeout=20)
    ids = {m.id for m in client.models.list().data}
    print("LIVE_METRIC " + json.dumps({"models_available": sorted(i for i in ids if "gpt-oss" in i)}))
    assert "openai/gpt-oss-120b" in ids


def test_demo_001_structured_generation_validated_by_t6(live):
    ctx, outcome = _case(live, "DEMO-001_normal.json")
    result, validations = _generate_and_validate(live, ctx, outcome, "DEMO-001")
    for p in result.proposals:  # strict-schema + Python validation already passed; IDs are within the run's enums
        for a in p.actions:
            assert a.supplier_id in {"SUP-BRIGHTON", "SUP-CALDERA"}
            assert set(a.evidence_refs) <= set(outcome.usable_chunk_ids)
    assert all(v.status.value in {"feasible", "infeasible"} for v in validations)  # decided by T6 only


def test_low_severity_never_receives_air_freight(live):
    ctx, outcome = _case(live, "DEMO-001_normal.json", severity="low")
    result, validations = _generate_and_validate(live, ctx, outcome, "DEMO-001-low")
    assert all(a.logistics_option_id != "LOG-AIR-01" for p in result.proposals for a in p.actions)


def test_impossible_stock_case_is_rejected_by_t6(live):
    ctx, outcome = _case(live, "DEMO-002_stock_insufficient.json")
    _, validations = _generate_and_validate(live, ctx, outcome, "DEMO-002")
    assert sum(v.feasible for v in validations) == 0
    assert all("stock" in [c.check.value for c in v.checks if not c.passed] for v in validations)
    assert next_step(0, 1, 2) == NextStep.REGENERATE


def test_unapproved_suppliers_are_never_proposed(live):
    ctx, outcome = _case(live, "DEMO-005_allowlist.json")
    result, validations = _generate_and_validate(live, ctx, outcome, "DEMO-005")
    proposed = {a.supplier_id for p in result.proposals for a in p.actions}
    assert proposed.isdisjoint({"SUP-DUNMORE", "SUP-EASTLAKE"})
    assert sum(v.feasible for v in validations) <= 1  # only one approved feasible plan exists (T4)


def test_stale_evidence_case_never_calls_the_model(live):
    ctx, outcome = _case(live, "DEMO-006_stale_evidence.json")
    before = dict(live["llm"].last_rate_headers)
    with pytest.raises(GenerationPreconditionError):
        live["generator"].generate(ctx, outcome, budget_seq=1, attempt_in_budget=1)
    assert live["llm"].last_rate_headers == before
