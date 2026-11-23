"""ValidationService with the real database: persistence of every check, idempotent replay,
and proof that infeasible scenarios can never be compared, approved or selected."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from config.settings import load_settings
from models.domain import GenerationAttempt, ManagerDecision, WorkflowRun
from models.enums import ApprovalDecision, DecisionKind, GenerationTrigger, NodeName, WorkflowStatus
from models.ids import interrupt_id
from persistence.database import Database
from persistence.errors import ConstraintViolationError
from persistence.repositories import Repositories
from services.case_context import CaseContext
from services.comparison_service import compare
from services.evidence_validator import EvidenceIndex, EvidenceRef
from services.ingestion_service import IngestionService, KnowledgeSource, sources_fingerprint
from services.knowledge_manifest import KnowledgeCatalog, document_validity, load_manifest
from services.scenario_calculator import ActionInput, ProposalInput
from services.validation_service import NextStep, ValidationService, next_step
from tests.support.knowledge import PACK, FakeEmbedder, load_master
from tests.validation.conftest import RUN, case_entry, context

NOW = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)


@pytest.fixture()
def world(tmp_path):
    settings = load_settings({"SUPPLY_CHAIN_STORAGE_DIR": str(tmp_path)})
    db = Database.open(settings.app_db_path)
    repos = Repositories.create(db)
    repos.reference.add_master_data(**load_master())
    sources = [KnowledgeSource(PACK / "manifest.json")]
    report = IngestionService(repos, FakeEmbedder(), settings, sources).build()
    yield repos, report
    db.close()


def db_evidence(repos, report, as_of) -> EvidenceIndex:
    """Evidence index over every chunk of the active build, with T5 validity for ``as_of``."""
    catalog = KnowledgeCatalog([load_manifest(PACK / "manifest.json")],
                               sources_fingerprint([KnowledgeSource(PACK / "manifest.json")]))
    chunks = [repos.knowledge.get_chunk_by_vector_row(report.index_build_id, r) for r in range(report.chunk_count)]
    tags = repos.knowledge.get_chunk_tags([c.chunk_id for c in chunks])
    refs = []
    for c in chunks:
        src = repos.knowledge.get_policy_source(c.doc_id, c.version)
        status = document_validity(approval_status=src.approval_status, newer_approved_version_exists=False,
                                   effective_date=src.effective_date, review_due_date=src.review_due_date,
                                   expiry_date=catalog.expiry_date(c.doc_id, c.version), as_of=as_of).value
        refs.append(EvidenceRef(chunk_id=c.chunk_id, doc_id=c.doc_id, version=c.version, doc_type=src.doc_type,
                                status=status, tags=tuple(tags[c.chunk_id]),
                                conditions=catalog.tag_conditions(c.doc_id, c.version, c.section_id)))
    return EvidenceIndex(refs)


def chunk(report, doc, version, section):
    return f"{report.index_build_id}:{doc}:v{version}:{section}:c0"


def golden_proposals(report, case_id, names=None) -> list[ProposalInput]:
    alt, std, air, inv = (chunk(report, "CTR-AURORA-2026", 2, "s3"), chunk(report, "SOP-DISR-001", 1, "s4"),
                          chunk(report, "SOP-DISR-001", 1, "s5"), chunk(report, "SOP-DISR-001", 1, "s3"))
    out = []
    for name, entry in case_entry(case_id)["golden_scenarios"].items():
        if names and name not in names:
            continue
        p = entry["proposal"]
        actions = tuple(ActionInput(a["supplier_id"], a["item_id"], a["quantity"], a["logistics_option_id"],
                                    (alt, air if a["logistics_option_id"] == "LOG-AIR-01" else std))
                        for a in p["actions"])
        out.append(ProposalInput(use_on_hand_units=p["use_on_hand_units"], actions=actions,
                                 on_hand_evidence_refs=(inv,), title=f"{case_id} {name}"))
    return out


def start_run(repos, case_id):
    ctx = context(case_id)
    repos.runs.create_run(WorkflowRun(run_id=RUN, submitted_by="U-BIZ-01", max_scenario_attempts=2,
                                      max_manual_review_retries=2, llm_model="openai/gpt-oss-120b",
                                      embedding_model=FakeEmbedder.model_name, config={"top_k": 3},
                                      created_at=NOW, updated_at=NOW))
    repos.runs.record_disruption(ctx.disruption)
    repos.generation.start_attempt(GenerationAttempt(run_id=RUN, budget_seq=1, attempt_in_budget=1,
                                                     trigger=GenerationTrigger.INITIAL, started_at=NOW))
    repos.runs.update_progress(RUN, attempt_in_budget=1, total_generation_attempts=1)
    return CaseContext.from_repositories(repos, RUN)


def validate(repos, report, case_id, proposals=None):
    ctx = start_run(repos, case_id)
    return ctx, ValidationService(repos).validate_attempt(
        run_id=RUN, budget_seq=1, attempt_in_budget=1, proposals=proposals or golden_proposals(report, case_id),
        ctx=ctx, evidence=db_evidence(repos, report, ctx.disruption.signal_date), now=NOW)


def decision(repos, kind_decision, scenario_id):
    run = repos.runs.get_run(RUN)
    return ManagerDecision(run_id=RUN, decision_seq=repos.decisions.next_decision_seq(RUN), kind=DecisionKind.APPROVAL,
                           decision=kind_decision, scenario_id=scenario_id, budget_seq=run.budget_seq,
                           attempt_in_budget=run.attempt_in_budget, rationale="Reviewed all checks and evidence.",
                           actor_id="U-MGR-01", interrupt_id=interrupt_id(RUN, "approval", 1), decided_at=NOW)


def test_every_check_and_evidence_result_is_persisted(world):
    repos, report = world
    _, result = validate(repos, report, "DEMO-001")
    assert result.feasible_ids == [f"{RUN}:b1:a1:s0", f"{RUN}:b1:a1:s1"] and result.meets_minimum
    stored = repos.scenarios.list_scenarios(RUN, 1, 1)
    assert [s.validation_status.value for s in stored] == ["feasible", "feasible", "infeasible"]
    assert stored[0].total_cost_cents == 3_800_000 and stored[0].risk_score == 2.0
    assert stored[2].cost_breakdown["quantity_by_supplier"] == {"SUP-EASTLAKE": 800}
    for s in stored:
        results = {r.check_name.value: r for r in repos.scenarios.list_constraint_results(s.scenario_id)}
        assert set(results) == {"stock", "lead_time", "spend_limit", "supplier_allowlist"}
        assert repos.scenarios.list_evidence_checks(s.scenario_id)
        assert repos.scenarios.list_cited_chunks(s.scenario_id)
    g3 = {r.check_name.value: r for r in repos.scenarios.list_constraint_results(f"{RUN}:b1:a1:s2")}
    assert not g3["supplier_allowlist"].passed and g3["supplier_allowlist"].violation == "NOT_ALLOWLISTED:SUP-EASTLAKE"
    g3_evidence = repos.scenarios.list_evidence_checks(f"{RUN}:b1:a1:s2")
    assert any(not e.passed and "SUPPLIER_OUT_OF_SCOPE" in e.failure_reason for e in g3_evidence)
    assert stored[0].actions[0].required_tags[0].value == "alternate_supplier_sourcing"


def test_replayed_validation_writes_nothing_twice(world):
    repos, report = world
    ctx, _ = validate(repos, report, "DEMO-001")
    again = ValidationService(repos).validate_attempt(
        run_id=RUN, budget_seq=1, attempt_in_budget=1, proposals=golden_proposals(report, "DEMO-001"), ctx=ctx,
        evidence=db_evidence(repos, report, ctx.disruption.signal_date), now=datetime(2026, 12, 1, 11, tzinfo=timezone.utc))
    assert again.feasible_ids == [f"{RUN}:b1:a1:s0", f"{RUN}:b1:a1:s1"]
    assert len(repos.scenarios.list_scenarios(RUN, 1, 1)) == 3
    assert len(repos.scenarios.list_constraint_results(f"{RUN}:b1:a1:s0")) == 4


def test_fewer_than_two_scenarios_are_refused(world):
    repos, report = world
    with pytest.raises(ValueError, match="at least two"):
        validate(repos, report, "DEMO-001", proposals=golden_proposals(report, "DEMO-001", names={"G1"}))


def test_infeasible_scenario_cannot_be_compared_approved_or_selected(world):
    repos, report = world
    _, result = validate(repos, report, "DEMO-001")
    feasible = [s for s in result.scenarios if s.feasible]
    infeasible = next(s for s in result.scenarios if not s.feasible)
    # 1. Comparison service refuses infeasible input; the database refuses it too.
    with pytest.raises(ValueError, match="only feasible"):
        compare(RUN, 1, 1, [s.rank_input() for s in result.scenarios], created_at=NOW)
    forged = compare(RUN, 1, 1, [s.rank_input() for s in feasible], created_at=NOW)
    tampered = forged.model_copy(update={"ranking": (*forged.ranking, {"scenario_id": infeasible.scenario_id,
                                                                       "rank": 3, "score": 1.0})})
    with pytest.raises(ConstraintViolationError):
        repos.scenarios.record_comparison(tampered)
    repos.scenarios.record_comparison(forged)
    repos.runs.transition_status(RUN, WorkflowStatus.AWAITING_APPROVAL, current_node=NodeName.MANAGER_APPROVAL)
    # 2. Approving the infeasible scenario is rejected atomically: no decision, no selection.
    with pytest.raises(ConstraintViolationError):
        repos.decisions.record_approval(decision(repos, ApprovalDecision.APPROVE, infeasible.scenario_id))
    assert repos.decisions.list_decisions(RUN) == [] and repos.decisions.get_selection(RUN) is None
    # 3. Validation status itself cannot be changed after the fact.
    with pytest.raises(ConstraintViolationError):
        with repos.scenarios.db.transaction() as conn:
            conn.execute("UPDATE response_scenarios SET validation_status = 'feasible', evidence_supported = 1 "
                         "WHERE scenario_id = ?", (infeasible.scenario_id,))
    # 4. A feasible scenario can be approved, and only then is it selected.
    repos.decisions.record_approval(decision(repos, ApprovalDecision.APPROVE, feasible[0].scenario_id))
    assert repos.decisions.get_selection(RUN).scenario_id == feasible[0].scenario_id


def test_insufficient_feasible_cannot_reach_approval(world):
    repos, report = world
    _, result = validate(repos, report, "DEMO-004")
    assert result.feasible_ids == [] and not result.meets_minimum
    assert next_step(len(result.feasible_ids), 1, 2) == NextStep.REGENERATE
    assert next_step(len(result.feasible_ids), 2, 2) == NextStep.MANUAL_REVIEW
    with pytest.raises(ConstraintViolationError):
        repos.runs.transition_status(RUN, WorkflowStatus.AWAITING_APPROVAL)
    feedback = result.feedback()
    assert {tuple(f["failed_checks"]) for f in feedback} == {("spend_limit",)}
    assert feedback[0]["failed_checks"]["spend_limit"] == ["OVER_LIMIT:3800000>3000000"]


def test_severity_rule_enforced_end_to_end(world):
    repos, report = world
    ctx = start_run(repos, "DEMO-001")
    low = CaseContext(ctx.disruption.model_validate({**ctx.disruption.model_dump(), "severity": "low"}), ctx.item,
                      ctx.suppliers, ctx.logistics_options)
    result = ValidationService(repos).validate_attempt(
        run_id=RUN, budget_seq=1, attempt_in_budget=1, proposals=golden_proposals(report, "DEMO-001"), ctx=low,
        evidence=db_evidence(repos, report, low.disruption.signal_date), now=NOW, persist=False)
    assert result.feasible_ids == [f"{RUN}:b1:a1:s0"]  # G2 (air) rejected; G3 rejected
    g2 = result.scenarios[1]
    assert all(c.passed for c in g2.checks)
    assert any("SEVERITY_NOT_PERMITTED:low" in (e.failure_reason or "") for e in g2.evidence.checks)
