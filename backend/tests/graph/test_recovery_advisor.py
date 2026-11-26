"""Recovery Advisor (docs/design/recovery_advisor.md) over the real graph, retrieval, calculator and checks.

The scripted model plays the policy-assessment role; everything else (eligibility, candidate search, the four
checks on hypothetical cases, validation, overrides, persistence and triggers) is the production code.
"""

from __future__ import annotations

import sqlite3

import pytest

from graph.errors import RequestRejected
from persistence.errors import ConstraintViolationError
from services.errors import ModelProviderError
from services.recovery_advisor import RecoveryAdvisor, apply_overrides, numbers_in, validate_assessment
from services.recovery_search import ALL_CHECKS, hypothetical
from services.case_context import CaseContext
from services.constraint_service import run_checks
from services.scenario_calculator import ActionInput, ProposalInput, calculate
from tests.support.graph import BUSINESS, MANAGER, RATIONALE


def _enums(schema):
    props = schema["$defs"]["assessment"]["properties"]
    return props["option_id"]["enum"], props["citations"]["items"]["enum"]


def aliases(messages):
    """alias -> chunk id, read back from the prompt's evidence blocks (doc_id, version and section identify the chunk)."""
    import re
    return {m[0]: m[1:] for m in re.findall(r'<evidence id="(E\d+)" doc="[^"]*" doc_id="([^"]+)" v="(\d+)" p="\d+" section="([^"]+)"',
                                            messages[-1]["content"])}


def tagged(repos, chunks, tag, messages=None):
    """The offered alias whose passage carries ``tag``."""
    amap = aliases(messages)
    for alias in chunks:
        doc, version, section = amap[alias]
        tags = [t for cid, ts in repos.knowledge.get_chunk_tags(_chunk_ids(repos, doc, version, section)).items() for t in ts]
        if any(t["tag"] == tag for t in tags):
            return alias
    raise AssertionError(f"no offered passage carries {tag}")


def _chunk_ids(repos, doc, version, section):
    with repos.knowledge.db.read() as conn:
        return [r[0] for r in conn.execute("SELECT chunk_id FROM document_chunks WHERE doc_id = ? AND version = ? "
                                           "AND section_id = ?", (doc, int(version), section))]


def good_assessment(repos, *, status="requires_new_authorisation", explanation=None, overrides=None):
    """A well-behaved model: cites the spend-approval passage for every option."""
    def build(schema, messages):
        options, chunks = _enums(schema)
        cite = tagged(repos, chunks, "spend_approval_policy", messages)
        rows = []
        for o in options:
            s = (overrides or {}).get(o, status)
            rows.append({"option_id": o, "policy_status": s, "citations": [] if s == "not_addressed" else [cite],
                         "explanation": explanation or "The approved documents tie this to the disruption notice."})
        return {"assessments": rows}
    return build


def advisor(w, llm=None):
    return RecoveryAdvisor(w.repos, w.runner.deps.generator, llm or w.llm, w.settings, clock=w.runner.deps.clock)


def to_review(world_factory, case_id, sub=None):
    w = world_factory(case_id, sub=sub or case_id)
    snap = w.start(case_id)
    assert snap.status == "manual_review" and snap.pending["reason_code"] == "insufficient_feasible_scenarios"
    return w, snap


def opt(record, kind):
    return next(o for o in record["options"]["options"] if o["kind"] == kind)


# ---- deterministic stage on the official cases ---------------------------------------------------------
def test_demo_004_spend_limit_options(world_factory):
    w, snap = to_review(world_factory, "DEMO-004")
    w.llm.script = [good_assessment(w.repos)]
    rec = advisor(w).analyse(w.runner.snapshot(snap.run_id), actor_id=MANAGER)
    spend = opt(rec, "spend_limit")
    assert spend["available"] and spend["required"]["cheapest_compliant_cost_cents"] == 3_800_000
    assert spend["required"]["approved_spend_limit_cents"] == 4_150_000
    assert [p["total_cost_cents"] for p in spend["plans"]] == [3_800_000, 4_150_000]
    qty = opt(rec, "quantity")
    assert qty["available"] and qty["required"]["required_demand_units"] == 800
    assert qty["required"]["coverage_percent"] == 80
    assert not opt(rec, "required_date")["available"]
    unapproved = opt(rec, "unapproved_supplier")
    assert unapproved["count"] == 2 and unapproved["required"]["suppliers_needed"] == ["SUP-DUNMORE"]
    assert rec["options"]["currently_feasible"] == 0 and rec["assessment_status"] == "assessed"


@pytest.mark.parametrize("case_id, expect", [
    ("DEMO-002", {"spend_limit": None, "required_date": None, "quantity": 1300}),
    ("DEMO-003", {"spend_limit": None, "required_date": 2, "quantity": None}),
    ("DEMO-005", {"spend_limit": None, "required_date": 2, "quantity": None}),
])
def test_official_failure_cases(world_factory, case_id, expect):
    w, snap = to_review(world_factory, case_id)
    w.llm.script = [good_assessment(w.repos)]
    rec = advisor(w).analyse(w.runner.snapshot(snap.run_id), actor_id=MANAGER)
    assert opt(rec, "spend_limit")["available"] is (expect["spend_limit"] is not None)
    date = opt(rec, "required_date")
    assert (date["required"] or {}).get("shift_days") == expect["required_date"]
    qty = opt(rec, "quantity")
    assert (qty["required"] or {}).get("required_demand_units") == expect["quantity"]
    if case_id == "DEMO-002":  # no limit or date change helps; the date-and-spend search confirms it
        assert not opt(rec, "date_and_spend")["available"] and opt(rec, "unapproved_supplier")["count"] == 21
    if case_id == "DEMO-003":  # at most 800 units can arrive on time, and only through one plan
        assert qty["required"]["max_units_single_plan"] == 800


def test_every_option_plan_passes_all_four_checks_under_its_hypothetical_case(world_factory):
    w, snap = to_review(world_factory, "DEMO-004")
    w.llm.script = [good_assessment(w.repos)]
    rec = advisor(w).analyse(w.runner.snapshot(snap.run_id), actor_id=MANAGER)
    ctx = CaseContext.from_repositories(w.repos, snap.run_id)
    for option in rec["options"]["options"]:
        if not option["available"] or option["kind"] == "unapproved_supplier":
            continue
        changes = {k: v for k, v in option["required"].items()
                   if k in ("approved_spend_limit_cents", "required_demand_units")}
        if "required_by_date" in option["required"]:
            from datetime import date
            changes["required_by_date"] = date.fromisoformat(option["required"]["required_by_date"])
        hctx = hypothetical(ctx, **changes)
        assert len(option["plans"]) == 2
        for plan in option["plans"]:
            proposal = ProposalInput(plan["use_on_hand_units"], tuple(
                ActionInput(a["supplier_id"], "ITEM-VALVE-200", a["quantity"], a["logistics_option_id"])
                for a in plan["actions"]))
            assert all(c.passed for c in run_checks(proposal, calculate(proposal, hctx), hctx)), option["kind"]
            assert plan["checks"] == {c: True for c in ALL_CHECKS}
        # ...and the same plans fail under the real case (they are hypothetical, never eligible)
        real = [all(c.passed for c in run_checks(p, calculate(p, ctx), ctx)) for p in (
            ProposalInput(pl["use_on_hand_units"], tuple(ActionInput(a["supplier_id"], "ITEM-VALVE-200", a["quantity"],
                                                                     a["logistics_option_id"]) for a in pl["actions"]))
            for pl in option["plans"])]
        assert not all(real)


def test_air_freight_is_never_suggested_when_evidence_does_not_authorise_it(world_factory):
    w = world_factory("DEMO-004", sub="low")
    snap = w.start("DEMO-004", severity="medium", reference="DEMO-004-LOW")
    assert snap.status == "manual_review"
    w.llm.script = [good_assessment(w.repos)]
    rec = advisor(w).analyse(w.runner.snapshot(snap.run_id), actor_id=MANAGER)
    assert "LOG-AIR-01" not in rec["options"]["sources"]["logistics_option_ids"]
    assert "LOG-AIR-01" in rec["options"]["sources"]["excluded_logistics_option_ids"]
    for option in rec["options"]["options"]:
        for plan in option["plans"]:
            assert all(a["mode"] != "air" for a in plan["actions"])


# ---- the advisor changes nothing -------------------------------------------------------------------------
def test_analysis_changes_no_workflow_state_and_review_still_works(world_factory):
    w, snap = to_review(world_factory, "DEMO-004")
    before = w.runner.snapshot(snap.run_id)
    run_before = w.repos.runs.get_run(snap.run_id)
    counts = {t: w.count(t, snap.run_id) for t in ("manager_decisions", "generation_attempts", "generation_budgets",
                                                   "response_scenarios", "scenario_selections", "reports")}
    calls = len(w.llm.calls)
    w.llm.script = [good_assessment(w.repos)]
    advisor(w).analyse(before, actor_id=MANAGER)
    after = w.runner.snapshot(snap.run_id)
    run_after = w.repos.runs.get_run(snap.run_id)
    assert after.status == "manual_review" and after.pending == before.pending
    assert (run_after.manual_review_retries_used, run_after.total_generation_attempts, run_after.budget_seq) == (
        run_before.manual_review_retries_used, run_before.total_generation_attempts, run_before.budget_seq)
    assert {t: w.count(t, snap.run_id) for t in counts} == counts
    assert w.repos.runs.get_disruption(snap.run_id).approved_spend_limit_cents == 3_000_000
    assert w.runner.allowed_review_actions(snap.run_id) == ["regenerate", "close", "escalate"]
    assert len(w.llm.calls) == calls + 1  # exactly one model call (the assessment)
    done = w.runner.review(snap.run_id, actor_id=MANAGER, action="close", rationale=RATIONALE)
    assert done.status == "closed"
    assert len(w.repos.recovery.list_for_run(snap.run_id)) == 1  # kept for audit


# ---- eligibility ------------------------------------------------------------------------------------------
def test_not_available_while_awaiting_approval(world_factory):
    w = world_factory("DEMO-001", sub="ok")
    snap = w.start("DEMO-001")
    with pytest.raises(RequestRejected) as err:
        advisor(w).analyse(snap, actor_id=MANAGER)
    assert err.value.status == 409 and w.llm.calls[-1:] and len(w.llm.calls) == 1


def test_not_available_for_evidence_reasons(world_factory):
    w = world_factory("DEMO-001", sub="stale")
    snap = w.start("DEMO-006")
    assert snap.pending["reason_code"] == "stale_source"
    with pytest.raises(RequestRejected) as err:
        advisor(w).analyse(snap, actor_id=MANAGER)
    assert err.value.status == 409 and w.llm.calls == []


def test_not_available_after_the_case_is_closed(world_factory):
    w, snap = to_review(world_factory, "DEMO-004")
    w.runner.review(snap.run_id, actor_id=MANAGER, action="close", rationale=RATIONALE)
    with pytest.raises(RequestRejected) as err:
        advisor(w).analyse(w.runner.snapshot(snap.run_id), actor_id=MANAGER)
    assert err.value.status == 409


def test_second_request_within_two_minutes_is_refused(world_factory):
    w, snap = to_review(world_factory, "DEMO-004")
    w.llm.script = [good_assessment(w.repos)]
    a = advisor(w)
    a.analyse(w.runner.snapshot(snap.run_id), actor_id=MANAGER)
    with pytest.raises(RequestRejected) as err:
        a.analyse(w.runner.snapshot(snap.run_id), actor_id=MANAGER)
    assert err.value.status == 429
    w.runner.deps.clock.t += __import__("datetime").timedelta(minutes=3)
    w.llm.script = [good_assessment(w.repos)]
    second = a.analyse(w.runner.snapshot(snap.run_id), actor_id=MANAGER)
    assert second["analysis_seq"] == 2
    assert [r["analysis_seq"] for r in w.repos.recovery.list_for_run(snap.run_id)] == [2, 1]


# ---- model stage: validation, overrides and failure ------------------------------------------------------
def test_overrides_unapproved_and_notice_bound_changes(world_factory):
    w, snap = to_review(world_factory, "DEMO-004")
    w.llm.script = [good_assessment(w.repos, status="permitted")]
    rec = advisor(w).analyse(w.runner.snapshot(snap.run_id), actor_id=MANAGER)
    rows = {a["option_id"]: a for a in rec["assessment"]["assessments"]}
    assert rows["OPT-UNAPPROVED"]["policy_status"] == "not_permitted" and rows["OPT-UNAPPROVED"]["override"]
    for oid in ("OPT-SPEND", "OPT-QTY"):
        assert rows[oid]["model_status"] == "permitted"
        assert rows[oid]["policy_status"] == "requires_new_authorisation" and rows[oid]["override"]
    assert all(c["doc_id"] == "POL-SUPPLIER-003" for r in rows.values() for c in r["citations"])
    # the model sees short aliases; the stored citations are the full chunk ids
    _, offered = _enums(w.llm.calls[-1]["schema"])
    assert offered and all(a.startswith("E") and a[1:].isdigit() for a in offered)
    assert all(c["chunk_id"].count(":") == 4 and "POL-SUPPLIER-003" in c["chunk_id"]
               for r in rows.values() for c in r["citations"])


def test_invented_figure_gets_one_reask_then_is_accepted(world_factory):
    w, snap = to_review(world_factory, "DEMO-004")
    w.llm.script = [good_assessment(w.repos, explanation="Raise the limit to 45,000 dollars."),
                    good_assessment(w.repos, explanation="This needs a revised, authorised disruption notice.")]
    rec = advisor(w).analyse(w.runner.snapshot(snap.run_id), actor_id=MANAGER)
    assert rec["assessment_status"] == "assessed" and rec["assessment"]["reasks"] == 1
    assert any("45000" in e for e in rec["assessment"]["validation_errors"])
    feedback = w.llm.calls[-1]["messages"][-1]["content"]
    assert "previous_answer_problems" in feedback and "45000" in feedback


def test_a_figure_from_the_options_own_facts_is_accepted(world_factory):
    w, snap = to_review(world_factory, "DEMO-004")
    w.llm.script = [lambda schema, m: {"assessments": [
        {**row, "explanation": "A limit of 41,500 needs a revised notice."} if row["option_id"] == "OPT-SPEND" else row
        for row in good_assessment(w.repos)(schema, m)["assessments"]]}]
    rec = advisor(w).analyse(w.runner.snapshot(snap.run_id), actor_id=MANAGER)
    assert rec["assessment_status"] == "assessed" and rec["assessment"]["reasks"] == 0


def test_persistent_invalid_output_stores_deterministic_options_only(world_factory):
    w, snap = to_review(world_factory, "DEMO-004")
    bad = good_assessment(w.repos, explanation="Use 99,999 units.")
    w.llm.script = [bad, bad]
    rec = advisor(w).analyse(w.runner.snapshot(snap.run_id), actor_id=MANAGER)
    assert rec["assessment_status"] == "assessment_unavailable" and rec["assessment"]["assessments"] == []
    assert opt(rec, "spend_limit")["required"]["approved_spend_limit_cents"] == 4_150_000


def test_provider_error_is_recorded_as_unavailable(world_factory):
    w, snap = to_review(world_factory, "DEMO-004")
    w.llm.script = [ModelProviderError("rate limited", kind="rate_limited")]
    rec = advisor(w).analyse(w.runner.snapshot(snap.run_id), actor_id=MANAGER)
    assert rec["assessment_status"] == "assessment_unavailable" and "rate_limited" in rec["assessment"]["error"]
    assert w.runner.snapshot(snap.run_id).status == "manual_review"


def test_validation_rules_unit():
    options = {"OPT-SPEND": {"kind": "spend_limit"}, "OPT-UNAPPROVED": {"kind": "unapproved_supplier"}}
    allowed = {"OPT-SPEND": numbers_in("41500 38000"), "OPT-UNAPPROVED": set()}
    ok = {"assessments": [
        {"option_id": "OPT-SPEND", "policy_status": "requires_new_authorisation", "explanation": "Needs 41,500.00.",
         "citations": ["C1"]},
        {"option_id": "OPT-UNAPPROVED", "policy_status": "not_addressed", "explanation": "Not covered.",
         "citations": []}]}
    assert len(validate_assessment(ok, options, {"C1"}, allowed)) == 2
    cases = [
        ({**ok["assessments"][0], "citations": ["C9"]}, "usable evidence"),
        ({**ok["assessments"][0], "citations": []}, "needs at least one citation"),
        ({**ok["assessments"][0], "explanation": "x" * 401}, "longer than"),
        ({**ok["assessments"][0], "explanation": "About 40,000."}, "figures"),
    ]
    from services.errors import ModelOutputError
    for row, message in cases:
        with pytest.raises(ModelOutputError) as err:
            validate_assessment({"assessments": [row, ok["assessments"][1]]}, options, {"C1"}, allowed)
        assert any(message in e for e in err.value.errors), message
    with pytest.raises(ModelOutputError):  # an option missing
        validate_assessment({"assessments": [ok["assessments"][0]]}, options, {"C1"}, allowed)
    with pytest.raises(ModelOutputError):  # assessed twice
        validate_assessment({"assessments": [ok["assessments"][0]] * 2 + [ok["assessments"][1]]}, options, {"C1"},
                            allowed)
    out = apply_overrides([{"option_id": "OPT-UNAPPROVED", "policy_status": "permitted", "explanation": "",
                            "citations": []}], options)
    assert out[0]["policy_status"] == "not_permitted" and out[0]["model_status"] == "permitted"


# ---- database guards ----------------------------------------------------------------------------------------
def test_database_guards(world_factory):
    w, snap = to_review(world_factory, "DEMO-004")
    w.llm.script = [good_assessment(w.repos)]
    advisor(w).analyse(w.runner.snapshot(snap.run_id), actor_id=MANAGER)
    conn = sqlite3.connect(w.settings.app_db_path)
    try:
        for sql in ("UPDATE recovery_analyses SET assessment_status = 'assessed'", "DELETE FROM recovery_analyses"):
            with pytest.raises(sqlite3.IntegrityError, match="immutable"):
                conn.execute(sql)
    finally:
        conn.close()
    with pytest.raises(ConstraintViolationError):  # a business user cannot record an analysis
        w.repos.recovery.record_analysis(run_id=snap.run_id, review_seq=1, requested_by=BUSINESS, options={},
                                         assessment=None, assessment_status="not_required", llm_model=None,
                                         index_build_id=None, created_at=w.runner.deps.clock())
    w.runner.review(snap.run_id, actor_id=MANAGER, action="close", rationale=RATIONALE)
    with pytest.raises(ConstraintViolationError):  # nor on a resolved review case
        w.repos.recovery.record_analysis(run_id=snap.run_id, review_seq=1, requested_by=MANAGER, options={},
                                         assessment=None, assessment_status="not_required", llm_model=None,
                                         index_build_id=None, created_at=w.runner.deps.clock())
