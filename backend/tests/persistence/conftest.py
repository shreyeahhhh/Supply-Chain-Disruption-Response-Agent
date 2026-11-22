"""Persistence fixtures: a migrated temporary app.db and a builder that walks a run
through the workflow using the real Pydantic models and the real schema/triggers."""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import date, datetime, timedelta, timezone

import pytest

from models.domain import (
    ConstraintResult,
    Comparison,
    Disruption,
    DocumentChunk,
    EvidenceCheck,
    GenerationAttempt,
    GenerationBudget,
    IndexBuild,
    InventoryItem,
    LogisticsOption,
    ManagerDecision,
    ManualReviewCase,
    PolicySection,
    PolicySource,
    Report,
    ResponseScenario,
    RetrievedEvidence,
    ScenarioAction,
    ScenarioSelection,
    SectionTag,
    Supplier,
    User,
    WorkflowRun,
    to_db_row,
)
from models.enums import (
    ApprovalDecision,
    BudgetGrant,
    CheckName,
    ChunkEvidenceStatus,
    DecisionKind,
    DocApprovalStatus,
    DocType,
    EvidenceTag,
    GenerationTrigger,
    ManualReviewAction,
    ManualReviewReason,
    Role,
    ScenarioValidationStatus,
    Severity,
    TransportMode,
)
from models.ids import interrupt_id, new_run_id, scenario_id
from persistence.db import connect
from persistence.migrations import apply_migrations

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
SHA = hashlib.sha256(b"x").hexdigest()


def insert(conn: sqlite3.Connection, table: str, row: dict, on_conflict: str | None = None) -> None:
    cols = ", ".join(row)
    params = ", ".join(f":{c}" for c in row)
    suffix = " ON CONFLICT DO NOTHING" if on_conflict == "nothing" else ""
    conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({params}){suffix}", row)


def count(conn: sqlite3.Connection, table: str, where: str = "1=1", params: tuple = ()) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", params).fetchone()[0]


@pytest.fixture()
def db(tmp_path):
    conn = connect(tmp_path / "app.db")
    conn.isolation_level = None  # autocommit: each statement is its own transaction
    apply_migrations(conn)
    yield conn
    conn.close()


class Builder:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.clock = T0

    def tick(self) -> datetime:
        self.clock += timedelta(seconds=1)
        return self.clock

    # ---- reference data and knowledge ------------------------------------------------
    def seed_reference(self) -> None:
        for user in [
            User(user_id="mgr1", display_name="Manager One", role=Role.SUPPLY_CHAIN_MANAGER),
            User(user_id="mgr_off", display_name="Former Manager", role=Role.SUPPLY_CHAIN_MANAGER, active=False),
            User(user_id="biz1", display_name="Business User", role=Role.BUSINESS_USER),
            User(user_id="exp1", display_name="Domain Expert", role=Role.DOMAIN_EXPERT),
        ]:
            insert(self.conn, "users", to_db_row(user))
        for s in [
            Supplier(supplier_id="S1", name="Primary", allowlist_status="approved", lead_time_days=6,
                     capacity_units=2000, unit_price_cents=3500, risk_rating=3, contract_ref="SUP-CONTRACT"),
            Supplier(supplier_id="S2", name="Alt Two", allowlist_status="approved", lead_time_days=5,
                     capacity_units=600, unit_price_cents=4000, risk_rating=2),
            Supplier(supplier_id="S3", name="Alt Three", allowlist_status="approved", lead_time_days=7,
                     capacity_units=500, unit_price_cents=4500, risk_rating=2),
            Supplier(supplier_id="S4", name="Unlisted", allowlist_status="not_approved", lead_time_days=3,
                     capacity_units=2000, unit_price_cents=3000, risk_rating=4),
            Supplier(supplier_id="S0", name="Zero Cap", allowlist_status="approved", lead_time_days=1,
                     capacity_units=0, unit_price_cents=1000, risk_rating=1),
        ]:
            insert(self.conn, "suppliers", to_db_row(s))
        insert(self.conn, "inventory_items", to_db_row(
            InventoryItem(item_id="ITEM-A", description="Widget", stock_on_hand=250, reorder_level=50, demand_units=1000)))
        for o in [
            LogisticsOption(option_id="L1", route="Air", mode=TransportMode.AIR, cost_cents=600000, transit_days=2, risk_rating=1),
            LogisticsOption(option_id="L2", route="Sea", mode=TransportMode.SEA, cost_cents=150000, transit_days=12, risk_rating=3),
            LogisticsOption(option_id="L3", route="Road", mode=TransportMode.ROAD, cost_cents=250000, transit_days=4, risk_rating=2),
        ]:
            insert(self.conn, "logistics_options", to_db_row(o))

    def seed_knowledge(self) -> None:
        docs = [
            ("SUP-CONTRACT", 2, DocType.CONTRACT, DocApprovalStatus.APPROVED),
            ("SOP-DISRUPTION", 1, DocType.SOP, DocApprovalStatus.APPROVED),
            ("SUP-POLICY", 3, DocType.SUPPLIER_POLICY, DocApprovalStatus.APPROVED),
            ("DRAFT-DOC", 1, DocType.SOP, DocApprovalStatus.DRAFT),
        ]
        for doc_id, version, doc_type, status in docs:
            insert(self.conn, "policy_sources", to_db_row(PolicySource(
                doc_id=doc_id, version=version, name=doc_id.title(), doc_type=doc_type, approval_status=status,
                approved_by="exp1" if status == DocApprovalStatus.APPROVED else None,
                effective_date=date(2026, 1, 1), review_due_date=date(2027, 6, 30),
                file_name=f"{doc_id}-v{version}.pdf", sha256=SHA, page_count=2, registered_at=T0)))
        sections = [
            ("SUP-CONTRACT", 2, "alt", DocType.CONTRACT, [(EvidenceTag.ALTERNATE_SUPPLIER_SOURCING, None, None)]),
            ("SOP-DISRUPTION", 1, "air", DocType.SOP, [(EvidenceTag.EXPEDITED_AIR_FREIGHT, None, (TransportMode.AIR,))]),
            ("SOP-DISRUPTION", 1, "std", DocType.SOP,
             [(EvidenceTag.STANDARD_FREIGHT, None, (TransportMode.ROAD, TransportMode.SEA))]),
            ("SOP-DISRUPTION", 1, "inv", DocType.SOP, [(EvidenceTag.USE_ON_HAND_INVENTORY, None, None)]),
            ("SUP-POLICY", 3, "allow", DocType.SUPPLIER_POLICY, [(EvidenceTag.SUPPLIER_ALLOWLIST_POLICY, None, None)]),
            ("DRAFT-DOC", 1, "d1", DocType.SOP, []),
        ]
        insert(self.conn, "index_builds", to_db_row(IndexBuild(
            index_build_id="IB1", embedding_model="sentence-transformers/all-MiniLM-L6-v2", embedding_dim=384,
            normalized=True, distance="inner_product_on_unit_vectors", chunk_size=700, chunk_overlap=80,
            source_versions=({"doc_id": "SUP-CONTRACT", "version": 2},), manifest_sha256=SHA,
            index_file_sha256=SHA, built_at=T0, is_active=True)))
        for row_no, (doc_id, version, section_id, doc_type, tags) in enumerate(sections):
            insert(self.conn, "policy_sections", to_db_row(PolicySection(
                doc_id=doc_id, version=version, section_id=section_id, heading=section_id.upper(),
                page_start=1, page_end=1)))
            for tag, suppliers, modes in tags:
                insert(self.conn, "section_tags", to_db_row(SectionTag(
                    doc_id=doc_id, version=version, section_id=section_id, doc_type=doc_type, tag=tag,
                    scope_supplier_ids=suppliers, scope_modes=modes), exclude=("doc_type",)))
            insert(self.conn, "document_chunks", to_db_row(DocumentChunk(
                chunk_id=self.chunk(doc_id, version, section_id), index_build_id="IB1", doc_id=doc_id,
                version=version, section_id=section_id, page=1, chunk_index=0, char_start=0, char_end=600,
                text=f"Text of {section_id}", vector_row=row_no)))

    @staticmethod
    def chunk(doc_id: str, version: int, section_id: str) -> str:
        return f"{doc_id}:v{version}:{section_id}:c0"

    # ---- run lifecycle ----------------------------------------------------------------
    def new_run(self, max_attempts: int = 2, max_retries: int = 2) -> str:
        run_id = new_run_id()
        insert(self.conn, "workflow_runs", to_db_row(WorkflowRun(
            run_id=run_id, submitted_by="biz1", max_scenario_attempts=max_attempts,
            max_manual_review_retries=max_retries, llm_model="openai/gpt-oss-120b", llm_reasoning_effort="low",
            embedding_model="sentence-transformers/all-MiniLM-L6-v2", index_build_id="IB1",
            config={"top_k": 3, "groq_api_key_configured": True}, created_at=T0, updated_at=T0)))
        insert(self.conn, "disruptions", to_db_row(Disruption(
            run_id=run_id, case_id="DEMO-001", disruption_type="port_closure", affected_supplier_id="S1",
            affected_item_id="ITEM-A", affected_supplier_remaining_capacity=0, severity=Severity.HIGH,
            signal_date=date(2026, 12, 1), required_by_date=date(2026, 12, 15), required_demand_units=1000,
            approved_spend_limit_cents=5_000_000, source_filename="DEMO-001.json", source_sha256=SHA,
            received_at=T0)))
        insert(self.conn, "generation_budgets", to_db_row(GenerationBudget(
            run_id=run_id, budget_seq=1, max_attempts=max_attempts, granted_by=BudgetGrant.INITIAL, granted_at=T0)))
        return run_id

    def set_run(self, run_id: str, **fields) -> None:
        fields.setdefault("updated_at", self.tick().isoformat())
        sets = ", ".join(f"{k} = :{k}" for k in fields)
        self.conn.execute(f"UPDATE workflow_runs SET {sets} WHERE run_id = :run_id", {**fields, "run_id": run_id})

    def run(self, run_id: str) -> sqlite3.Row:
        return self.conn.execute("SELECT * FROM workflow_runs WHERE run_id = ?", (run_id,)).fetchone()

    def start_attempt(self, run_id: str, trigger=GenerationTrigger.INITIAL, decision_seq=None) -> tuple[int, int]:
        r = self.run(run_id)
        budget, attempt = r["budget_seq"], r["attempt_in_budget"] + 1
        insert(self.conn, "generation_attempts", to_db_row(GenerationAttempt(
            run_id=run_id, budget_seq=budget, attempt_in_budget=attempt, trigger=trigger,
            trigger_decision_seq=decision_seq, started_at=self.tick())))
        self.set_run(run_id, attempt_in_budget=attempt, total_generation_attempts=r["total_generation_attempts"] + 1)
        return budget, attempt

    def add_scenario(self, run_id: str, budget: int, attempt: int, idx: int, *, on_conflict=None) -> str:
        sid = scenario_id(run_id, budget, attempt, idx)
        scen = ResponseScenario(
            scenario_id=sid, run_id=run_id, budget_seq=budget, attempt_in_budget=attempt, idx=idx,
            title=f"Scenario {idx}", use_on_hand_units=200,
            actions=(ScenarioAction(action_idx=0, supplier_id="S2", item_id="ITEM-A", quantity=600,
                                    logistics_option_id="L3", delivery_date=date(2026, 12, 10),
                                    line_purchase_cost_cents=2_400_000,
                                    required_tags=(EvidenceTag.ALTERNATE_SUPPLIER_SOURCING, EvidenceTag.STANDARD_FREIGHT),
                                    evidence_refs=(self.chunk("SUP-CONTRACT", 2, "alt"),)),),
            total_cost_cents=3_800_000, purchase_cost_cents=3_300_000, logistics_cost_cents=500_000,
            lead_time_days=11, latest_delivery_date=date(2026, 12, 12), risk_score=2.0, created_at=self.tick())
        insert(self.conn, "response_scenarios", to_db_row(scen, exclude=("actions",)), on_conflict)
        for action in scen.actions:
            insert(self.conn, "scenario_actions", to_db_row(action, extra={"scenario_id": sid}), on_conflict)
        return sid

    def record_checks(self, sid: str, *, failing: tuple[CheckName, ...] = (), evidence_ok: bool = True) -> None:
        for check in CheckName:
            failed = check in failing
            insert(self.conn, "constraint_results", to_db_row(ConstraintResult(
                scenario_id=sid, check_name=check, passed=not failed, observed="obs", threshold="thr",
                violation="VIOLATION" if failed else None, evaluated_at=self.tick())))
        insert(self.conn, "evidence_checks", to_db_row(EvidenceCheck(
            scenario_id=sid, claim_ref="action:0", required_tag=EvidenceTag.ALTERNATE_SUPPLIER_SOURCING,
            passed=evidence_ok, supporting_chunk_ids=(self.chunk("SUP-CONTRACT", 2, "alt"),) if evidence_ok else (),
            failure_reason=None if evidence_ok else "no chunk with required tag")))

    def validate(self, sid: str, status: ScenarioValidationStatus, evidence_supported: bool = True) -> None:
        self.conn.execute(
            "UPDATE response_scenarios SET validation_status = ?, evidence_supported = ?, validated_at = ? "
            "WHERE scenario_id = ?", (status.value, int(evidence_supported), self.tick().isoformat(), sid))

    def feasible_scenarios(self, run_id: str, n: int = 2) -> list[str]:
        budget, attempt = self.start_attempt(run_id)
        sids = []
        for idx in range(n):
            sid = self.add_scenario(run_id, budget, attempt, idx)
            self.record_checks(sid)
            self.validate(sid, ScenarioValidationStatus.FEASIBLE)
            sids.append(sid)
        return sids

    def compare(self, run_id: str, sids: list[str]) -> None:
        r = self.run(run_id)
        insert(self.conn, "comparisons", to_db_row(Comparison(
            run_id=run_id, budget_seq=r["budget_seq"], attempt_in_budget=r["attempt_in_budget"],
            ranking=tuple({"scenario_id": s, "rank": i + 1, "score": 0.1 * i} for i, s in enumerate(sids)),
            rationale=({"text": "deterministic"},), weights={"cost": 0.4, "lead_time": 0.3, "risk": 0.3},
            created_at=self.tick())))

    def to_awaiting(self, run_id: str) -> list[str]:
        sids = self.feasible_scenarios(run_id)
        self.compare(run_id, sids)
        self.set_run(run_id, status="awaiting_approval", current_node="manager_approval")
        return sids

    def next_decision_seq(self, run_id: str) -> int:
        return self.conn.execute(
            "SELECT COALESCE(MAX(decision_seq), 0) + 1 FROM manager_decisions WHERE run_id = ?", (run_id,)).fetchone()[0]

    def approval_decision(self, run_id: str, decision: ApprovalDecision, scenario: str | None,
                          actor: str = "mgr1", on_conflict=None, seq: int | None = None) -> ManagerDecision:
        r = self.run(run_id)
        seq = seq or self.next_decision_seq(run_id)
        d = ManagerDecision(
            run_id=run_id, decision_seq=seq, kind=DecisionKind.APPROVAL, decision=decision,
            scenario_id=scenario, budget_seq=r["budget_seq"], attempt_in_budget=r["attempt_in_budget"],
            rationale="Lowest cost option that meets every check.", actor_id=actor,
            interrupt_id=interrupt_id(run_id, "approval", seq), decided_at=self.tick())
        insert(self.conn, "manager_decisions", to_db_row(d), on_conflict)
        return d

    def approve_and_report(self, run_id: str) -> str:
        sids = self.to_awaiting(run_id)
        d = self.approval_decision(run_id, ApprovalDecision.APPROVE, sids[0])
        insert(self.conn, "scenario_selections", to_db_row(ScenarioSelection(
            run_id=run_id, scenario_id=sids[0], approval_decision_seq=d.decision_seq, selected_at=self.tick())))
        self.set_run(run_id, status="in_progress", current_node="reporting")
        insert(self.conn, "reports", to_db_row(Report(
            run_id=run_id, selected_scenario_id=sids[0], approval_decision_seq=d.decision_seq,
            report={"selected": sids[0]}, created_at=self.tick())))
        self.set_run(run_id, status="completed")
        return sids[0]

    def open_review(self, run_id: str, reason=ManualReviewReason.INSUFFICIENT_FEASIBLE_SCENARIOS,
                    allowed=(ManualReviewAction.REGENERATE, ManualReviewAction.CLOSE, ManualReviewAction.ESCALATE)) -> int:
        if self.run(run_id)["status"] != "manual_review":
            self.set_run(run_id, status="manual_review", current_node="manual_review")
        seq = self.conn.execute(
            "SELECT COALESCE(MAX(review_seq), 0) + 1 FROM manual_review_cases WHERE run_id = ?", (run_id,)).fetchone()[0]
        insert(self.conn, "manual_review_cases", to_db_row(ManualReviewCase(
            run_id=run_id, review_seq=seq, reason_code=reason, allowed_actions=allowed,
            knowledge_fingerprint_at_open=SHA, opened_at=self.tick())))
        return seq

    def review_decision(self, run_id: str, review_seq: int, action: ManualReviewAction, on_conflict=None,
                        actor: str = "mgr1") -> ManagerDecision:
        seq = self.next_decision_seq(run_id)
        d = ManagerDecision(
            run_id=run_id, decision_seq=seq, kind=DecisionKind.MANUAL_REVIEW, decision=action,
            review_seq=review_seq, rationale="Reviewed with the domain expert; see notes.", actor_id=actor,
            interrupt_id=interrupt_id(run_id, "manual_review", review_seq),
            grants_new_budget=action in (ManualReviewAction.RETRY_RETRIEVAL, ManualReviewAction.REGENERATE),
            decided_at=self.tick())
        insert(self.conn, "manager_decisions", to_db_row(d), on_conflict)
        return d

    def resolve_review(self, run_id: str, review_seq: int, decision_seq: int) -> None:
        self.conn.execute(
            "UPDATE manual_review_cases SET status = 'resolved', outcome_decision_seq = ?, resolved_at = ? "
            "WHERE run_id = ? AND review_seq = ?", (decision_seq, self.tick().isoformat(), run_id, review_seq))

    def evidence_row(self, run_id: str, rank: int = 1, chunk=("SUP-CONTRACT", 2, "alt"), query_id="Q-ALT",
                     doc_type=DocType.CONTRACT, tag=EvidenceTag.ALTERNATE_SUPPLIER_SOURCING) -> dict:
        doc_id, version, section = chunk
        return to_db_row(RetrievedEvidence(
            run_id=run_id, retrieval_round=1, query_id=query_id, query_text="alternate sourcing terms",
            doc_type=doc_type, tag=tag, rank=rank, chunk_id=self.chunk(doc_id, version, section), score=0.71,
            doc_id=doc_id, doc_name=doc_id.title(), version=version, approval_status=DocApprovalStatus.APPROVED,
            page=1, section_id=section, evidence_status=ChunkEvidenceStatus.USABLE, created_at=T0))


@pytest.fixture()
def b(db) -> Builder:
    builder = Builder(db)
    builder.seed_reference()
    builder.seed_knowledge()
    return builder
