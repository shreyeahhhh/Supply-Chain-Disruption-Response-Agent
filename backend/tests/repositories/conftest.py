"""Fixtures for repository tests: a migrated file database, the Repositories bundle,
seeded master data/knowledge (through the repositories themselves) and a small flow helper."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import pytest

from models.domain import (
    Comparison,
    ConstraintResult,
    Disruption,
    DocumentChunk,
    EvidenceAssessment,
    EvidenceCheck,
    GenerationAttempt,
    IndexBuild,
    InventoryItem,
    LogisticsOption,
    ManagerDecision,
    ManualReviewCase,
    NodeEvent,
    PolicySection,
    PolicySource,
    Report,
    ResponseScenario,
    RetrievedEvidence,
    ScenarioAction,
    SectionTag,
    Supplier,
    User,
    WorkflowRun,
)
from models.enums import (
    ApprovalDecision,
    CheckName,
    DecisionKind,
    DocType,
    EvidenceTag,
    GenerationTrigger,
    ManualReviewAction,
    ManualReviewReason,
    NodeEventStatus,
    NodeName,
    Role,
    Severity,
    TransportMode,
    WorkflowStatus,
)
from models.ids import interrupt_id, new_run_id, scenario_id
from persistence.database import Database
from persistence.repositories import Repositories

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
SHA = hashlib.sha256(b"doc").hexdigest()
ALT = "SUP-CONTRACT:v2:alt:c0"
STD = "SOP-DISRUPTION:v1:std:c0"


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self) -> datetime:
        self.t += timedelta(seconds=1)
        return self.t


@pytest.fixture()
def db_path(tmp_path):
    return tmp_path / "app.db"


@pytest.fixture()
def db(db_path):
    database = Database.open(db_path)
    yield database
    database.close()


@pytest.fixture()
def repos(db) -> Repositories:
    return Repositories.create(db)


def master_data():
    return dict(
        users=[
            User(user_id="mgr1", display_name="Manager", role=Role.SUPPLY_CHAIN_MANAGER),
            User(user_id="biz1", display_name="Business", role=Role.BUSINESS_USER),
            User(user_id="exp1", display_name="Expert", role=Role.DOMAIN_EXPERT),
        ],
        suppliers=[
            Supplier(supplier_id="S1", name="Primary", allowlist_status="approved", lead_time_days=6,
                     capacity_units=2000, unit_price_cents=3500, risk_rating=3, contract_ref="SUP-CONTRACT"),
            Supplier(supplier_id="S2", name="Alt Two", allowlist_status="approved", lead_time_days=5,
                     capacity_units=600, unit_price_cents=4000, risk_rating=2),
            Supplier(supplier_id="S3", name="Alt Three", allowlist_status="approved", lead_time_days=7,
                     capacity_units=500, unit_price_cents=4500, risk_rating=2),
            Supplier(supplier_id="S4", name="Unlisted", allowlist_status="not_approved", lead_time_days=3,
                     capacity_units=2000, unit_price_cents=3000, risk_rating=4),
        ],
        inventory_items=[InventoryItem(item_id="ITEM-A", description="Widget", stock_on_hand=250, reorder_level=50,
                                       demand_units=1000)],
        logistics_options=[
            LogisticsOption(option_id="L1", route="Air", mode=TransportMode.AIR, cost_cents=600000, transit_days=2,
                            risk_rating=1),
            LogisticsOption(option_id="L2", route="Sea", mode=TransportMode.SEA, cost_cents=150000, transit_days=12,
                            risk_rating=3),
            LogisticsOption(option_id="L3", route="Road", mode=TransportMode.ROAD, cost_cents=250000, transit_days=4,
                            risk_rating=2),
        ],
    )


def source(doc_id, version, doc_type, status="approved", review_due=date(2027, 6, 30), sha=SHA):
    return PolicySource(doc_id=doc_id, version=version, name=doc_id.title(), doc_type=doc_type,
                        approval_status=status, approved_by="exp1" if status == "approved" else None,
                        effective_date=date(2026, 1, 1), review_due_date=review_due, file_name=f"{doc_id}.pdf",
                        sha256=sha, page_count=1, registered_at=T0)


def section(doc_id, version, section_id):
    return PolicySection(doc_id=doc_id, version=version, section_id=section_id, heading=section_id.upper(),
                         page_start=1, page_end=1)


def seed_knowledge(repos: Repositories) -> None:
    k = repos.knowledge
    k.register_document(source("SUP-CONTRACT", 2, DocType.CONTRACT), [section("SUP-CONTRACT", 2, "alt")],
                        [SectionTag(doc_id="SUP-CONTRACT", version=2, section_id="alt", doc_type=DocType.CONTRACT,
                                    tag=EvidenceTag.ALTERNATE_SUPPLIER_SOURCING)])
    k.register_document(source("SOP-DISRUPTION", 1, DocType.SOP), [section("SOP-DISRUPTION", 1, "std")],
                        [SectionTag(doc_id="SOP-DISRUPTION", version=1, section_id="std", doc_type=DocType.SOP,
                                    tag=EvidenceTag.STANDARD_FREIGHT, scope_modes=(TransportMode.ROAD,))])
    k.register_document(source("DRAFT-DOC", 1, DocType.SOP, status="draft"), [section("DRAFT-DOC", 1, "d")])
    build = IndexBuild(index_build_id="IB1", embedding_model="sentence-transformers/all-MiniLM-L6-v2",
                       embedding_dim=384, normalized=True, distance="inner_product_on_unit_vectors", chunk_size=700,
                       chunk_overlap=80, source_versions=({"doc_id": "SUP-CONTRACT", "version": 2},),
                       manifest_sha256=SHA, index_file_sha256=SHA, built_at=T0, is_active=False)
    chunks = [
        DocumentChunk(chunk_id=ALT, index_build_id="IB1", doc_id="SUP-CONTRACT", version=2, section_id="alt", page=1,
                      chunk_index=0, char_start=0, char_end=650, text="Alternate sourcing clause.", vector_row=0),
        DocumentChunk(chunk_id=STD, index_build_id="IB1", doc_id="SOP-DISRUPTION", version=1, section_id="std",
                      page=1, chunk_index=0, char_start=0, char_end=640, text="Road freight rules.", vector_row=1),
    ]
    k.add_index_build(build, chunks)
    k.activate_index_build("IB1")


@pytest.fixture()
def master() -> dict:
    return master_data()


@pytest.fixture()
def make_source():
    return source


@pytest.fixture()
def seeded(repos) -> Repositories:
    repos.reference.add_master_data(**master_data())
    seed_knowledge(repos)
    return repos


@dataclass
class Flow:
    """Drives one run through the workflow using only repository calls."""

    repos: Repositories
    clock: Clock

    def new_run(self, case_id="DEMO-001", max_attempts=2, max_retries=2) -> str:
        run_id = new_run_id()
        now = self.clock()
        self.repos.runs.create_run(WorkflowRun(
            run_id=run_id, submitted_by="biz1", max_scenario_attempts=max_attempts,
            max_manual_review_retries=max_retries, llm_model="openai/gpt-oss-120b", llm_reasoning_effort="low",
            embedding_model="sentence-transformers/all-MiniLM-L6-v2", index_build_id="IB1",
            config={"top_k": 3, "groq_api_key_configured": True}, created_at=now, updated_at=now))
        self.repos.runs.record_disruption(self.disruption(run_id, case_id))
        return run_id

    def disruption(self, run_id, case_id="DEMO-001") -> Disruption:
        return Disruption(run_id=run_id, case_id=case_id, disruption_type="port_closure", affected_supplier_id="S1",
                          affected_item_id="ITEM-A", severity=Severity.HIGH, signal_date=date(2026, 12, 1),
                          required_by_date=date(2026, 12, 15), required_demand_units=1000,
                          approved_spend_limit_cents=5_000_000, source_filename="DEMO-001.json",
                          source_sha256=SHA, received_at=T0)

    def evidence(self, run_id, rnd=1):
        ev = [RetrievedEvidence(run_id=run_id, retrieval_round=rnd, query_id="Q-ALT", query_text="alternate sourcing",
                                doc_type=DocType.CONTRACT, tag=EvidenceTag.ALTERNATE_SUPPLIER_SOURCING, rank=1,
                                chunk_id=ALT, score=0.72, doc_id="SUP-CONTRACT", doc_name="Sup-Contract", version=2,
                                approval_status="approved", page=1, section_id="alt", evidence_status="usable",
                                created_at=self.clock())]
        asm = [EvidenceAssessment(run_id=run_id, retrieval_round=rnd, query_id="Q-ALT", doc_type=DocType.CONTRACT,
                                  tag=EvidenceTag.ALTERNATE_SUPPLIER_SOURCING, status="evidenced",
                                  assessed_at=self.clock())]
        return ev, asm

    def attempt(self, run_id, budget=1, attempt=1, trigger=GenerationTrigger.INITIAL, decision_seq=None):
        return GenerationAttempt(run_id=run_id, budget_seq=budget, attempt_in_budget=attempt, trigger=trigger,
                                 trigger_decision_seq=decision_seq, started_at=self.clock())

    def scenario(self, run_id, budget=1, attempt=1, idx=0) -> ResponseScenario:
        return ResponseScenario(
            scenario_id=scenario_id(run_id, budget, attempt, idx), run_id=run_id, budget_seq=budget,
            attempt_in_budget=attempt, idx=idx, title=f"Scenario {idx}", use_on_hand_units=200,
            actions=(ScenarioAction(action_idx=0, supplier_id="S2", item_id="ITEM-A", quantity=600,
                                    logistics_option_id="L3", delivery_date=date(2026, 12, 10),
                                    line_purchase_cost_cents=2_400_000,
                                    required_tags=(EvidenceTag.ALTERNATE_SUPPLIER_SOURCING, EvidenceTag.STANDARD_FREIGHT),
                                    evidence_refs=(ALT, STD)),),
            total_cost_cents=3_800_000, purchase_cost_cents=3_300_000, logistics_cost_cents=500_000,
            lead_time_days=11, latest_delivery_date=date(2026, 12, 12), risk_score=2.0, created_at=self.clock())

    def results(self, sid, failing=()):
        return [ConstraintResult(scenario_id=sid, check_name=c, passed=c not in failing, observed="o", threshold="t",
                                 violation="V" if c in failing else None, evaluated_at=self.clock())
                for c in CheckName]

    def checks(self, sid, ok=True):
        return [EvidenceCheck(scenario_id=sid, claim_ref="action:0", required_tag=EvidenceTag.ALTERNATE_SUPPLIER_SOURCING,
                              passed=ok, supporting_chunk_ids=(ALT,) if ok else (),
                              failure_reason=None if ok else "missing tag")]

    def generate(self, run_id, budget=1, attempt=1, n=2, failing_idx=()) -> list[str]:
        r = self.repos
        r.generation.start_attempt(self.attempt(run_id, budget, attempt))
        run = r.runs.get_run(run_id)
        r.runs.update_progress(run_id, attempt_in_budget=attempt, budget_seq=budget,
                               total_generation_attempts=run.total_generation_attempts + 1)
        scenarios = [self.scenario(run_id, budget, attempt, i) for i in range(n)]
        r.scenarios.add_scenarios(scenarios)
        for i, s in enumerate(scenarios):
            failing = (CheckName.SPEND_LIMIT,) if i in failing_idx else ()
            r.scenarios.record_validation(s.scenario_id, self.results(s.scenario_id, failing), self.checks(s.scenario_id),
                                          evidence_supported=True, validated_at=self.clock())
        return [s.scenario_id for s in scenarios]

    def to_awaiting(self, run_id) -> list[str]:
        sids = self.generate(run_id)
        run = self.repos.runs.get_run(run_id)
        self.repos.scenarios.record_comparison(Comparison(
            run_id=run_id, budget_seq=run.budget_seq, attempt_in_budget=run.attempt_in_budget,
            ranking=tuple({"scenario_id": s, "rank": i + 1, "score": 0.1 * i} for i, s in enumerate(sids)),
            rationale=({"text": "deterministic"},), weights={"cost": 0.4, "lead_time": 0.3, "risk": 0.3},
            created_at=self.clock()))
        self.repos.runs.transition_status(run_id, WorkflowStatus.AWAITING_APPROVAL,
                                          current_node=NodeName.MANAGER_APPROVAL)
        return sids

    def approval(self, run_id, decision: ApprovalDecision, scenario=None, seq=None, actor="mgr1",
                 rationale="Lowest cost plan that passes every check.") -> ManagerDecision:
        run = self.repos.runs.get_run(run_id)
        seq = seq or self.repos.decisions.next_decision_seq(run_id)
        return ManagerDecision(run_id=run_id, decision_seq=seq, kind=DecisionKind.APPROVAL, decision=decision,
                               scenario_id=scenario, budget_seq=run.budget_seq, attempt_in_budget=run.attempt_in_budget,
                               rationale=rationale, actor_id=actor,
                               interrupt_id=interrupt_id(run_id, "approval", run.attempt_in_budget),
                               decided_at=self.clock())

    def review_case(self, run_id, reason=ManualReviewReason.INSUFFICIENT_FEASIBLE_SCENARIOS,
                    allowed=(ManualReviewAction.REGENERATE, ManualReviewAction.CLOSE, ManualReviewAction.ESCALATE),
                    seq=1) -> ManualReviewCase:
        return ManualReviewCase(run_id=run_id, review_seq=seq, reason_code=reason, allowed_actions=allowed,
                                knowledge_fingerprint_at_open=self.repos.knowledge.knowledge_fingerprint(),
                                opened_at=self.clock())

    def review_decision(self, run_id, review_seq, action: ManualReviewAction) -> ManagerDecision:
        seq = self.repos.decisions.next_decision_seq(run_id)
        return ManagerDecision(run_id=run_id, decision_seq=seq, kind=DecisionKind.MANUAL_REVIEW, decision=action,
                               review_seq=review_seq, rationale="Discussed with the domain expert today.",
                               actor_id="mgr1", interrupt_id=interrupt_id(run_id, "manual_review", review_seq),
                               grants_new_budget=action in (ManualReviewAction.RETRY_RETRIEVAL,
                                                            ManualReviewAction.REGENERATE),
                               decided_at=self.clock())

    def node_started(self, run_id, step, node) -> NodeEvent:
        return NodeEvent(run_id=run_id, step=step, node=node, status=NodeEventStatus.STARTED, started_at=self.clock())

    def report(self, run_id, sid, seq) -> Report:
        return Report(run_id=run_id, selected_scenario_id=sid, approval_decision_seq=seq,
                      report={"selected_scenario_id": sid, "checks": 4}, created_at=self.clock())


@pytest.fixture()
def flow(seeded) -> Flow:
    return Flow(seeded, Clock())
