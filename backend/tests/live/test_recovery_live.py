"""LIVE Recovery Advisor policy assessment (pytest -m live_llm -s).

Drafting uses the scripted model (the documented DEMO-004 golden plans), so the only live call is the policy
assessment itself. Requires GROQ_API_KEY in backend/.env. Prints one LIVE_RECOVERY line (never the key).
"""

from __future__ import annotations

import json

import pytest

from config.settings import load_settings
from services.llm_service import GroqStructuredClient
from services.recovery_advisor import RecoveryAdvisor
from tests.support.graph import MANAGER, ScriptedLLM, make_world, proposals_payload

pytestmark = pytest.mark.live_llm


def test_demo_004_recovery_assessment_with_live_groq(tmp_path):
    base = load_settings()
    if not base.groq_api_key_configured:
        pytest.skip("GROQ_API_KEY not configured in backend/.env")
    w = make_world(tmp_path, ScriptedLLM())
    w.llm.default = proposals_payload(w.picker, "DEMO-004")
    try:
        _run(w, base)
    finally:
        w.close()


def _run(w, base):
    snap = w.start("DEMO-004")
    assert snap.pending["reason_code"] == "insufficient_feasible_scenarios"
    live = GroqStructuredClient(base)
    advisor = RecoveryAdvisor(w.repos, w.runner.deps.generator, live, base, clock=w.runner.deps.clock)
    rec = advisor.analyse(w.runner.snapshot(snap.run_id), actor_id=MANAGER)
    rows = {a["option_id"]: a for a in (rec["assessment"] or {}).get("assessments", [])}
    print("LIVE_RECOVERY " + json.dumps({
        "status": rec["assessment_status"], "error": (rec["assessment"] or {}).get("error"),
        "reasks": (rec["assessment"] or {}).get("reasks"), "usage": (rec["assessment"] or {}).get("usage"),
        "assessments": {k: (v["model_status"], v["policy_status"], [c["doc_id"] + ":" + c["section_id"] for c in v["citations"]],
                            v["explanation"]) for k, v in rows.items()}}))
    if rec["assessment_status"] == "assessment_unavailable" and "rate_limited" in (rec["assessment"] or {}).get("error", ""):
        pytest.skip("Groq rate limit reached; the analysis was stored with deterministic options only")
    assert rec["assessment_status"] == "assessed"
    assert set(rows) == {"OPT-SPEND", "OPT-QTY", "OPT-UNAPPROVED"}
    assert rows["OPT-UNAPPROVED"]["policy_status"] == "not_permitted"
    assert rows["OPT-SPEND"]["policy_status"] in {"requires_new_authorisation", "not_addressed"}
    for row in rows.values():
        assert row["policy_status"] == "not_addressed" or row["citations"]
