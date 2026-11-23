"""The eight BRD v1.3 nodes plus the Manual Review and Controlled Error control nodes (plan §7.3).

Nodes orchestrate only. Retrieval (T5), generation (T7), validation and comparison (T6) and persistence
(T3) are called through their existing services; nothing here recomputes a figure, a check, an evidence
rule or a ranking.

Idempotency (plan §6.1): every write uses a stable key derived from state counters, never a clock or a
random value, so a node that re-executes (after an interrupt or a crash) repeats the same writes, which
the repositories treat as no-ops. ``manager_approval`` writes nothing before ``interrupt()``;
``manual_review`` performs only idempotent writes before it (status and the review case).

Routing reads only ``state["route"]`` values set here from deterministic results, never LLM or document text.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from langgraph.types import interrupt
from pydantic import ValidationError

from graph.deps import GraphDeps
from graph.errors import BlockingDataError, GuardViolation, InputValidationError
from graph.nodes.supplier_context import assess_supplier_context, blocking
from graph.review_policy import currently_allowed, envelope
from graph.serialization import evidence_rows, outcome_from_state, outcome_to_state, proposal_from_state, proposal_to_state
from models.domain import GenerationAttempt, GenerationBudget, ManagerDecision, ManualReviewCase, Report, RunError
from models.enums import (
    ApprovalDecision,
    BudgetGrant,
    DecisionKind,
    DocType,
    GenerationTrigger,
    ManualReviewAction,
    ManualReviewReason,
    NodeName,
    ScenarioValidationStatus,
    TERMINAL_STATUSES,
    WorkflowStatus,
)
from models.ids import approval_interrupt_seq, interrupt_id, scenario_id as make_scenario_id
from models.signal import DisruptionSignal
from persistence.errors import RecordNotFoundError
from services.case_context import CaseContext
from services.comparison_service import DEFAULT_WEIGHTS, RankInput, compare
from services.errors import GenerationError
from services.evidence_validator import EvidenceIndex
from services.retrieval_service import build_query_plan
from services.scenario_generator import record_generation_outcome
from services.validation_service import NextStep, next_step

RATIONALE_MIN_CHARS = 10
HUMAN_TRIGGERS = {GenerationTrigger.MANAGER_REQUEST_CHANGES, GenerationTrigger.MANUAL_REVIEW_REGENERATE,
                  GenerationTrigger.MANUAL_REVIEW_RETRY_RETRIEVAL}


def to_manual_review(reason: str, detail: dict | None = None, **extra: Any) -> dict:
    ManualReviewReason(reason)  # only T2 reason codes
    return {"route": "manual_review", "manual_review": {"reason_code": reason, "detail": detail or {}}, **extra}


class WorkflowNodes:
    def __init__(self, deps: GraphDeps):
        self.d = deps

    # ---- helpers ---------------------------------------------------------------------------
    @property
    def repos(self):
        return self.d.repos

    def _ctx(self, run_id: str) -> CaseContext:
        return CaseContext.from_repositories(self.repos, run_id)

    def _max_attempts(self, state) -> int:
        return int(state["config"]["max_scenario_attempts"])

    def _max_retries(self, state) -> int:
        return int(state["config"]["max_manual_review_retries"])

    def _status(self, run_id: str) -> WorkflowStatus:
        return self.repos.runs.get_run(run_id).status

    def _transition(self, run_id: str, to: WorkflowStatus, node: NodeName | None = None) -> None:
        self.repos.runs.transition_status(run_id, to, current_node=node)

    def _decision_seq(self, run_id: str, iid: str) -> int:
        existing = self.repos.decisions.get_decision_by_interrupt(run_id, iid)
        return existing.decision_seq if existing else self.repos.decisions.next_decision_seq(run_id)

    # ---- 1. Signal Intake ---------------------------------------------------------------------
    def signal_intake(self, state: dict) -> dict:
        raw = state["raw_input"]
        limit = int(state["config"]["max_upload_bytes"])
        filename = str(raw.get("filename") or "")
        if not filename.lower().endswith(".json") or len(filename) > 255:
            raise InputValidationError("the signal file must be a .json file", code="INVALID_FILE_TYPE")
        content_type = str(raw.get("content_type") or "").split(";")[0].strip().lower()
        if content_type != "application/json":
            raise InputValidationError("the content type must be application/json", code="INVALID_CONTENT_TYPE")
        if int(raw.get("size_bytes") or 0) > limit:
            raise InputValidationError(f"the signal exceeds {limit} bytes", code="FILE_TOO_LARGE")
        if raw.get("decode_error") or not isinstance(raw.get("text"), str):
            raise InputValidationError("the signal is not valid UTF-8 text", code="INVALID_ENCODING")
        text = raw["text"]
        if len(text.encode("utf-8")) > limit:
            raise InputValidationError(f"the signal exceeds {limit} bytes", code="FILE_TOO_LARGE")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise InputValidationError(f"malformed JSON at line {exc.lineno} column {exc.colno}",
                                       code="MALFORMED_JSON") from None
        if not isinstance(data, dict):
            raise InputValidationError("the signal must be a JSON object", code="SCHEMA_INVALID")
        try:
            signal = DisruptionSignal.model_validate(data)
        except ValidationError as exc:
            problems = "; ".join(f"{'.'.join(str(p) for p in e['loc']) or '(root)'}: {e['msg']}"
                                 for e in exc.errors(include_url=False, include_input=False))
            raise InputValidationError(f"signal schema validation failed: {problems}", code="SCHEMA_INVALID") from None
        for getter, value, label in ((self.repos.reference.get_supplier, signal.affected_supplier_id, "supplier"),
                                     (self.repos.reference.get_inventory_item, signal.affected_item_id, "item")):
            try:
                getter(value)
            except RecordNotFoundError:
                raise InputValidationError(f"unknown affected {label} {value!r}", code="UNKNOWN_REFERENCE",
                                           field=f"affected_{label}_id") from None
        disruption = signal.to_disruption(run_id=state["run_id"], source_filename=filename,
                                          source_sha256=raw["sha256"],
                                          received_at=datetime.fromisoformat(raw["received_at"]))
        self.repos.runs.record_disruption(disruption)
        return {"route": "ok", "case_input": disruption.model_dump(mode="json")}

    # ---- 2. Supplier Context --------------------------------------------------------------------
    def supplier_context(self, state: dict) -> dict:
        r = self.repos.reference
        disruption = self.repos.runs.get_disruption(state["run_id"])
        contracts = {s.doc_id for s in self.repos.knowledge.list_approved_policy_sources()
                     if s.doc_type == DocType.CONTRACT}
        context, flags = assess_supplier_context(
            disruption, {i.item_id: i for i in r.list_inventory_items()}, {s.supplier_id: s for s in r.list_suppliers()},
            {o.option_id: o for o in r.list_logistics_options()}, contracts)
        detail = {"data_flags": flags}
        if blocking(flags):
            codes = ", ".join(f["code"] for f in blocking(flags))
            raise BlockingDataError(f"blocking data flags: {codes}", flags)
        return {"route": "ok", "supplier_context": context, "data_flags": flags, "_event_detail": detail}

    # ---- 3. Policy Retrieval ----------------------------------------------------------------------
    def _query_plan(self, run_id: str):
        ctx = self._ctx(run_id)
        return ctx, build_query_plan(ctx.disruption, list(ctx.suppliers.values()), ctx.item,
                                     list(ctx.logistics_options.values()))

    def policy_retrieval(self, state: dict) -> dict:
        run_id = state["run_id"]
        retrieval_round = int(state["retrieval_round"]) + 1
        ctx, plan = self._query_plan(run_id)
        outcome = self.d.retrieval.retrieve(run_id=run_id, retrieval_round=retrieval_round, queries=plan,
                                            as_of=ctx.disruption.signal_date, now=self.d.clock())
        build = self.repos.knowledge.get_active_index_build()
        if outcome.index_build_id:
            self.repos.runs.update_progress(run_id, index_build_id=outcome.index_build_id)
        fingerprint = self.repos.knowledge.knowledge_fingerprint()
        out_state = outcome_to_state(outcome)
        update = {
            "retrieval_round": retrieval_round,
            "retrieval_queries": [{"query_id": q.query_id, "doc_type": q.doc_type.value,
                                   "tag": None if q.tag is None else q.tag.value, "text": q.text} for q in plan],
            "retrieved_evidence": evidence_rows(out_state),
            "usable_chunk_ids": list(outcome.usable_chunk_ids),
            "evidence_assessment": {"overall": outcome.overall.value, "reason": outcome.reason,
                                    "retrieval_round": retrieval_round,
                                    "per_query": {r["query"]["query_id"]: r["status"] for r in out_state["results"]},
                                    "outcome": out_state},
            "knowledge_refs": [{"doc_id": s.doc_id, "version": s.version, "name": s.name, "doc_type": s.doc_type.value,
                                "approval_status": s.approval_status.value,
                                "review_due_date": s.review_due_date.isoformat()}
                               for s in self.repos.knowledge.list_approved_policy_sources()],
            "index_metadata": {} if build is None else {
                "index_build_id": build.index_build_id, "embedding_model": build.embedding_model,
                "embedding_dim": build.embedding_dim, "normalized": build.normalized, "distance": build.distance,
                "chunk_size": build.chunk_size, "chunk_overlap": build.chunk_overlap,
                "manifest_sha256": build.manifest_sha256, "knowledge_fingerprint": fingerprint},
            "model_config": {**state["model_config"], "index_build_id": outcome.index_build_id},
            "_event_detail": {"retrieval_round": retrieval_round, "overall": outcome.overall.value},
        }
        if outcome.all_evidenced:
            return {"route": "ok", **update}
        return to_manual_review(outcome.overall.value, {"retrieval_round": retrieval_round,
                                                        "per_query": update["evidence_assessment"]["per_query"],
                                                        "reason": outcome.reason}, **update)

    # ---- 4. Scenario Generation ---------------------------------------------------------------------
    def scenario_generation(self, state: dict) -> dict:
        run_id = state["run_id"]
        budget, attempt = int(state["budget_seq"]), int(state["attempt_in_budget"]) + 1
        total = int(state["total_generation_attempts"]) + 1
        max_attempts, max_retries = self._max_attempts(state), self._max_retries(state)
        if attempt > max_attempts or total > max_attempts * (1 + max_retries):
            raise GuardViolation("generation attempt budget exceeded", code="ATTEMPT_LIMIT")
        ctx = self._ctx(run_id)
        outcome = outcome_from_state(state["evidence_assessment"]["outcome"])
        if not outcome.all_evidenced:
            raise GuardViolation("generation requires fully evidenced retrieval", code="UNSUPPORTED_GENERATION")
        allowed = self.d.generator.allowed_options(ctx, EvidenceIndex.from_retrieval(outcome))  # T7 eligibility
        if not allowed["supplier_ids"] or not allowed["logistics_option_ids"]:
            return to_manual_review(ManualReviewReason.INSUFFICIENT_FEASIBLE_SCENARIOS.value,
                                    {"reason": "no eligible supplier or logistics option; no model call was made",
                                     "eligible_suppliers": allowed["supplier_ids"],
                                     "eligible_logistics_options": allowed["logistics_option_ids"]})
        trigger = GenerationTrigger(state["pending_generation_trigger"])
        trigger_seq = (state.get("manager_decision") or {}).get("decision_seq") if trigger in HUMAN_TRIGGERS else None
        row = GenerationAttempt(run_id=run_id, budget_seq=budget, attempt_in_budget=attempt, trigger=trigger,
                                trigger_decision_seq=trigger_seq, feedback=tuple(state["generation_feedback"]),
                                started_at=self.d.clock())
        self.repos.generation.start_attempt(row)
        self.repos.runs.update_progress(run_id, attempt_in_budget=attempt, total_generation_attempts=total)
        counters = {"attempt_in_budget": attempt, "total_generation_attempts": total, "scenarios": [],
                    "constraint_results": [], "evidence_checks": [], "feasible_scenario_ids": [], "comparison": None}
        try:
            result = self.d.generator.generate(ctx, outcome, budget_seq=budget, attempt_in_budget=attempt,
                                               feedback=list(state["generation_feedback"]))
        except GenerationError as exc:
            record_generation_outcome(self.repos, row, error=exc)
            return to_manual_review(exc.manual_review_reason, {"error": type(exc).__name__,
                                                               "message": str(exc)[:300],
                                                               "budget_seq": budget, "attempt_in_budget": attempt},
                                    **counters)
        record_generation_outcome(self.repos, row, result=result)
        scenarios = [{"scenario_id": make_scenario_id(run_id, budget, attempt, idx), "validation_status": "pending",
                      "proposal": proposal_to_state(p)} for idx, p in enumerate(result.proposals)]
        return {"route": "ok", **counters, "scenarios": scenarios,
                "_event_detail": {"budget_seq": budget, "attempt_in_budget": attempt, "trigger": trigger.value,
                                  "scenarios": len(scenarios), "prompt_tokens": result.llm.prompt_tokens,
                                  "completion_tokens": result.llm.completion_tokens}}

    # ---- 5. Constraint Validation ---------------------------------------------------------------------
    def constraint_validation(self, state: dict) -> dict:
        run_id = state["run_id"]
        budget, attempt = int(state["budget_seq"]), int(state["attempt_in_budget"])
        ctx = self._ctx(run_id)
        evidence = EvidenceIndex.from_retrieval(outcome_from_state(state["evidence_assessment"]["outcome"]))
        proposals = [proposal_from_state(s["proposal"]) for s in state["scenarios"]]
        av = self.d.validation.validate_attempt(run_id=run_id, budget_seq=budget, attempt_in_budget=attempt,
                                                proposals=proposals, ctx=ctx, evidence=evidence, now=self.d.clock())
        scenarios, results, ev_checks = [], [], []
        for s, v in zip(state["scenarios"], av.scenarios):
            f = v.figures
            scenarios.append({**s, "validation_status": v.status.value, "evidence_supported": v.evidence.evidence_supported,
                              "total_cost_cents": f.total_cost_cents, "purchase_cost_cents": f.purchase_cost_cents,
                              "logistics_cost_cents": f.logistics_cost_cents, "lead_time_days": f.lead_time_days,
                              "latest_delivery_date": None if f.latest_delivery_date is None else f.latest_delivery_date.isoformat(),
                              "risk_score": f.risk_score})
            results += [{"scenario_id": v.scenario_id, "check": c.check.value, "passed": c.passed, "observed": c.observed,
                         "threshold": c.threshold, "violations": list(c.violations)} for c in v.checks]
            ev_checks += [{"scenario_id": v.scenario_id, "claim_ref": e.claim_ref,
                           "required_tag": str(getattr(e.required_tag, "value", e.required_tag)), "passed": e.passed,
                           "supporting_chunk_ids": list(e.supporting_chunk_ids), "failure_reason": e.failure_reason}
                          for e in v.evidence.checks]
        feasible = av.feasible_ids
        distinct = av.distinct_feasible_ids  # equivalent plans count once (services.scenario_identity)
        update = {"scenarios": scenarios, "constraint_results": results, "evidence_checks": ev_checks,
                  "feasible_scenario_ids": feasible,
                  "_event_detail": {"feasible": len(feasible), "distinct_feasible": len(distinct),
                                    "scenarios": len(scenarios)}}
        decision = next_step(len(distinct), attempt, self._max_attempts(state))  # T6 rule on distinct plans
        if decision == NextStep.RISK_COMPARISON:
            return {"route": "ok", **update}
        if decision == NextStep.REGENERATE:
            feedback = list(state["generation_feedback"]) + [{
                "source": GenerationTrigger.AUTO_RETRY_INSUFFICIENT_FEASIBLE.value, "budget_seq": budget,
                "attempt_in_budget": attempt, "feasible_count": len(feasible),
                "distinct_feasible_count": len(distinct), "scenarios": av.feedback()}]
            return {"route": "regenerate", **update, "generation_feedback": feedback,
                    "pending_generation_trigger": GenerationTrigger.AUTO_RETRY_INSUFFICIENT_FEASIBLE.value}
        return to_manual_review(ManualReviewReason.INSUFFICIENT_FEASIBLE_SCENARIOS.value,
                                {"feasible_count": len(feasible), "distinct_feasible_count": len(distinct),
                                 "budget_seq": budget, "attempt_in_budget": attempt,
                                 "feedback": av.feedback()}, **update)

    # ---- 6. Risk Comparison ------------------------------------------------------------------------------
    def risk_comparison(self, state: dict) -> dict:
        run_id = state["run_id"]
        budget, attempt = int(state["budget_seq"]), int(state["attempt_in_budget"])
        feasible = [s for s in self.repos.scenarios.list_scenarios(run_id, budget, attempt)
                    if s.validation_status == ScenarioValidationStatus.FEASIBLE]
        if len(feasible) < 2:
            raise GuardViolation("risk comparison requires at least two feasible scenarios", code="UNSUPPORTED_COMPARISON")
        inputs = [RankInput(scenario_id=s.scenario_id, title=s.title, validation_status=s.validation_status,
                            total_cost_cents=s.total_cost_cents, lead_time_days=s.lead_time_days,
                            latest_delivery_date=s.latest_delivery_date.isoformat() if s.latest_delivery_date else "",
                            risk_score=s.risk_score,
                            cited_chunk_ids=tuple(self.repos.scenarios.list_cited_chunks(s.scenario_id)))
                  for s in feasible]
        comparison = compare(run_id, budget, attempt, inputs, created_at=self.d.clock(), weights=dict(DEFAULT_WEIGHTS))
        self.repos.scenarios.record_comparison(comparison)  # never touches selection
        # Hand-off to the approval pause: the DB trigger requires this comparison and >= 2 feasible scenarios.
        self._transition(run_id, WorkflowStatus.AWAITING_APPROVAL, NodeName.MANAGER_APPROVAL)
        return {"route": "ok", "workflow_status": WorkflowStatus.AWAITING_APPROVAL.value,
                "comparison": {"budget_seq": budget, "attempt_in_budget": attempt,
                               "ranking": list(comparison.ranking), "rationale": list(comparison.rationale),
                               "weights": dict(comparison.weights)},
                "_event_detail": {"ranked": [r["scenario_id"] for r in comparison.ranking]}}

    # ---- 7. Manager Approval ------------------------------------------------------------------------------
    def approval_payload(self, state: dict) -> dict:
        run_id = state["run_id"]
        budget, attempt = int(state["budget_seq"]), int(state["attempt_in_budget"])
        iid = interrupt_id(run_id, "approval", approval_interrupt_seq(budget, attempt, self._max_attempts(state)))
        return {"kind": "manager_approval", "interrupt_id": iid, "run_id": run_id, "budget_seq": budget,
                "attempt_in_budget": attempt, "feasible_scenario_ids": list(state["feasible_scenario_ids"]),
                "comparison": state["comparison"],
                "scenarios": [{k: s.get(k) for k in ("scenario_id", "validation_status", "total_cost_cents",
                                                    "lead_time_days", "latest_delivery_date", "risk_score")}
                              for s in state["scenarios"]],
                "constraint_results": state["constraint_results"],
                "allowed_decisions": [d.value for d in ApprovalDecision]}

    def manager_approval(self, state: dict) -> dict:
        # No writes before interrupt(): this node re-executes from the top on resume.
        payload = self.approval_payload(state)
        answer = interrupt(payload)
        run_id, iid = state["run_id"], payload["interrupt_id"]
        budget, attempt = payload["budget_seq"], payload["attempt_in_budget"]
        decision, scenario_id, actor, rationale = self._check_approval_answer(answer, payload)
        seq = self._decision_seq(run_id, iid)
        record = ManagerDecision(run_id=run_id, decision_seq=seq, kind=DecisionKind.APPROVAL, decision=decision,
                                 scenario_id=scenario_id, budget_seq=budget, attempt_in_budget=attempt,
                                 rationale=rationale, actor_id=actor, interrupt_id=iid, decided_at=self.d.clock())
        self.repos.decisions.record_approval(record)  # approve also writes the selection, atomically
        summary = {"decision_seq": seq, "kind": "approval", "decision": decision.value, "scenario_id": scenario_id,
                   "actor_id": actor, "rationale": rationale, "interrupt_id": iid, "budget_seq": budget,
                   "attempt_in_budget": attempt}
        base = {"decision_seq": seq, "manager_decision": summary, "_event_detail": {"decision": decision.value}}
        if decision == ApprovalDecision.APPROVE:
            self._transition(run_id, WorkflowStatus.IN_PROGRESS, NodeName.REPORTING)
            return {"route": "approve", **base, "selected_scenario_id": scenario_id,
                    "workflow_status": WorkflowStatus.IN_PROGRESS.value}
        if decision == ApprovalDecision.REQUEST_CHANGES:
            feedback = list(state["generation_feedback"]) + [{
                "source": GenerationTrigger.MANAGER_REQUEST_CHANGES.value, "decision_seq": seq,
                "budget_seq": budget, "attempt_in_budget": attempt, "manager_comments": rationale}]
            if attempt < self._max_attempts(state):
                self._transition(run_id, WorkflowStatus.IN_PROGRESS, NodeName.SCENARIO_GENERATION)
                return {"route": "regenerate", **base, "generation_feedback": feedback,
                        "pending_generation_trigger": GenerationTrigger.MANAGER_REQUEST_CHANGES.value,
                        "workflow_status": WorkflowStatus.IN_PROGRESS.value}
            return to_manual_review(ManualReviewReason.REQUEST_CHANGES_BUDGET_EXHAUSTED.value,
                                    {"decision_seq": seq, "manager_comments": rationale}, **base,
                                    generation_feedback=feedback)
        return to_manual_review(ManualReviewReason.MANAGER_REJECTED.value,
                                {"decision_seq": seq, "rationale": rationale}, **base)

    def _check_approval_answer(self, answer: Any, payload: dict):
        """Defence in depth: the runner validates before resuming; anything invalid here is a guard violation."""
        if not isinstance(answer, dict) or answer.get("interrupt_id") != payload["interrupt_id"]:
            raise GuardViolation("resume value does not match the pending approval", code="INVALID_RESUME")
        try:
            decision = ApprovalDecision(answer.get("decision"))
        except ValueError:
            raise GuardViolation("unknown approval decision", code="INVALID_RESUME") from None
        rationale = str(answer.get("rationale") or "").strip()
        if len(rationale) < RATIONALE_MIN_CHARS:
            raise GuardViolation("rationale too short", code="INVALID_RESUME")
        scenario_id = answer.get("scenario_id") if decision == ApprovalDecision.APPROVE else None
        if decision == ApprovalDecision.APPROVE:
            feasible_now = self.repos.scenarios.feasible_scenario_ids(payload["run_id"], payload["budget_seq"],
                                                                     payload["attempt_in_budget"])
            if scenario_id not in feasible_now or scenario_id not in payload["feasible_scenario_ids"]:
                raise GuardViolation("only a feasible scenario of the current attempt can be approved",
                                     code="INVALID_APPROVAL")
        return decision, scenario_id, str(answer.get("actor_id") or ""), rationale

    # ---- 8. Reporting ------------------------------------------------------------------------------------------
    def reporting(self, state: dict) -> dict:
        run_id = state["run_id"]
        budget, attempt = int(state["budget_seq"]), int(state["attempt_in_budget"])
        selected = state.get("selected_scenario_id")
        run = self.repos.runs.get_run(run_id)
        selection = self.repos.decisions.get_selection(run_id)
        approvals = [d for d in self.repos.decisions.list_decisions(run_id)
                     if d.kind == DecisionKind.APPROVAL and d.decision == ApprovalDecision.APPROVE]
        feasible = self.repos.scenarios.feasible_scenario_ids(run_id, budget, attempt)
        problems = []
        if run.status != WorkflowStatus.IN_PROGRESS:
            problems.append(f"run status is {run.status.value}")
        if not selected or selection is None or not approvals:
            problems.append("no manager approval and selection exist for this run")
        else:
            approval = next((d for d in approvals if d.decision_seq == selection.approval_decision_seq), None)
            if approval is None or approval.scenario_id != selected or selection.scenario_id != selected:
                problems.append("the selected scenario does not match the approval decision")
            elif (approval.budget_seq, approval.attempt_in_budget) != (budget, attempt):
                problems.append("the approval belongs to a previous attempt")
            if selected not in feasible or selected not in state["feasible_scenario_ids"]:
                problems.append("the selected scenario is not a feasible scenario of the current attempt")
        if problems:
            raise GuardViolation("reporting guard failed: " + "; ".join(problems), code="REPORT_GUARD")
        report = self._build_report(state, approval, selected)
        self.repos.reports.save_report(Report(run_id=run_id, selected_scenario_id=selected,
                                              approval_decision_seq=approval.decision_seq, report=report,
                                              created_at=self.d.clock()))
        self._transition(run_id, WorkflowStatus.COMPLETED)
        return {"route": "ok", "final_report": report, "workflow_status": WorkflowStatus.COMPLETED.value}

    def _build_report(self, state: dict, approval: ManagerDecision, selected: str) -> dict:
        """Deterministic for a given run (no wall-clock values; plan note on ReportRepository)."""
        repos = self.repos
        run_id = state["run_id"]
        scenario = repos.scenarios.get_scenario(selected)
        round_ = int(state["retrieval_round"])
        evidence = {}
        for e in repos.evidence.list_evidence(run_id, round_):
            if e.chunk_id not in evidence or e.score > evidence[e.chunk_id]["score"]:
                evidence[e.chunk_id] = {"chunk_id": e.chunk_id, "doc_id": e.doc_id, "doc_name": e.doc_name,
                                        "version": e.version, "page": e.page, "section_id": e.section_id,
                                        "doc_type": e.doc_type.value, "score": round(e.score, 6),
                                        "query_id": e.query_id, "evidence_status": e.evidence_status.value}

        def cite(refs):
            return [evidence.get(r, {"chunk_id": r, "missing": True}) for r in refs]

        approver = repos.reference.get_user(approval.actor_id)
        proposal = next(s["proposal"] for s in state["scenarios"] if s["scenario_id"] == selected)
        return {
            "run_id": run_id,
            "case": state["case_input"],
            "data_flags": state["data_flags"],
            "selected_scenario": {
                "scenario_id": scenario.scenario_id, "title": scenario.title,
                "budget_seq": scenario.budget_seq, "attempt_in_budget": scenario.attempt_in_budget,
                "use_on_hand_units": scenario.use_on_hand_units,
                "on_hand_citations": cite(proposal["on_hand_evidence_refs"]),
                "total_cost_cents": scenario.total_cost_cents, "purchase_cost_cents": scenario.purchase_cost_cents,
                "logistics_cost_cents": scenario.logistics_cost_cents, "lead_time_days": scenario.lead_time_days,
                "latest_delivery_date": scenario.latest_delivery_date.isoformat() if scenario.latest_delivery_date else None,
                "risk_score": scenario.risk_score, "cost_breakdown": scenario.cost_breakdown,
                "actions": [{"action_idx": a.action_idx, "supplier_id": a.supplier_id, "item_id": a.item_id,
                             "quantity": a.quantity, "logistics_option_id": a.logistics_option_id,
                             "delivery_date": a.delivery_date.isoformat() if a.delivery_date else None,
                             "line_purchase_cost_cents": a.line_purchase_cost_cents,
                             "required_tags": [t.value for t in a.required_tags], "citations": cite(a.evidence_refs)}
                            for a in scenario.actions],
                "assumptions": list(scenario.assumptions), "trade_offs": list(scenario.trade_offs),
                "risk_narrative": scenario.risk_narrative,
            },
            "checks": [{"check": c.check_name.value, "passed": c.passed, "observed": c.observed,
                        "threshold": c.threshold, "violation": c.violation}
                       for c in repos.scenarios.list_constraint_results(selected)],
            "evidence_checks": [{"claim_ref": e.claim_ref, "required_tag": str(getattr(e.required_tag, "value", e.required_tag)),
                                 "passed": e.passed, "supporting_chunk_ids": list(e.supporting_chunk_ids)}
                                for e in repos.scenarios.list_evidence_checks(selected)],
            "comparison": state["comparison"],
            "decision": {"decision_seq": approval.decision_seq, "decision": approval.decision.value,
                         "rationale": approval.rationale, "approver_id": approval.actor_id,
                         "approver_name": approver.display_name, "decided_at": approval.decided_at.isoformat(),
                         "interrupt_id": approval.interrupt_id},
            "retrieval": {"retrieval_round": round_, "per_query": state["evidence_assessment"]["per_query"],
                          "index_metadata": state["index_metadata"]},
            "generation": {"budget_seq": state["budget_seq"], "attempt_in_budget": state["attempt_in_budget"],
                           "total_generation_attempts": state["total_generation_attempts"],
                           "manual_review_retries_used": state["manual_review_retries_used"]},
            "node_history": state["node_history"],
            "model_config": state["model_config"],
        }

    # ---- Manual Review (control node) ------------------------------------------------------------------------
    def _evidence_precheck(self, run_id: str) -> bool:
        """Non-persisting dry run of the same query plan; True only if every relevant query is now evidenced."""
        ctx, plan = self._query_plan(run_id)
        outcome = self.d.retrieval.retrieve(run_id=run_id, retrieval_round=1, queries=plan,
                                            as_of=ctx.disruption.signal_date, persist=False)
        return outcome.all_evidenced

    def review_actions(self, state: dict, reason: ManualReviewReason, fingerprint_at_open: str) -> list[str]:
        run_id = state["run_id"]
        return currently_allowed(
            reason, retries_used=int(state["manual_review_retries_used"]), max_retries=self._max_retries(state),
            fingerprint_now=self.repos.knowledge.knowledge_fingerprint(), fingerprint_at_open=fingerprint_at_open,
            fingerprint_at_retrieval=(state.get("index_metadata") or {}).get("knowledge_fingerprint"),
            last_round_evidenced=(state.get("evidence_assessment") or {}).get("overall") == "evidenced",
            evidence_precheck=lambda: self._evidence_precheck(run_id))

    def review_payload(self, state: dict) -> tuple[dict, ManualReviewCase | None]:
        """Payload of the pending (or about-to-open) review case; does not write."""
        run_id = state["run_id"]
        review_seq = int(state["review_seq"]) + 1
        pending = state["manual_review"]
        reason = ManualReviewReason(pending["reason_code"])
        case = next((c for c in self.repos.decisions.list_review_cases(run_id) if c.review_seq == review_seq), None)
        fp_open = case.knowledge_fingerprint_at_open if case else self.repos.knowledge.knowledge_fingerprint()
        return {"kind": "manual_review", "interrupt_id": interrupt_id(run_id, "manual_review", review_seq),
                "run_id": run_id, "review_seq": review_seq, "reason_code": reason.value,
                "detail": pending.get("detail") or {},
                "allowed_actions": self.review_actions(state, reason, fp_open),
                "envelope": envelope(reason, retries_used=int(state["manual_review_retries_used"]),
                                     max_retries=self._max_retries(state)),
                "manual_review_retries_used": int(state["manual_review_retries_used"]),
                "max_manual_review_retries": self._max_retries(state)}, case

    def manual_review(self, state: dict) -> dict:
        run_id = state["run_id"]
        expected_iid = interrupt_id(run_id, "manual_review", int(state["review_seq"]) + 1)
        already_decided = self.repos.decisions.get_decision_by_interrupt(run_id, expected_iid) is not None
        if not already_decided and self._status(run_id) != WorkflowStatus.MANUAL_REVIEW:
            self._transition(run_id, WorkflowStatus.MANUAL_REVIEW, NodeName.MANUAL_REVIEW)
        payload, case = self.review_payload(state)
        review_seq, reason = payload["review_seq"], ManualReviewReason(payload["reason_code"])
        if case is None:  # idempotent open (keyed by review_seq derived from state)
            self.repos.decisions.open_review_case(ManualReviewCase(
                run_id=run_id, review_seq=review_seq, reason_code=reason, detail=payload["detail"],
                allowed_actions=tuple(ManualReviewAction(a) for a in payload["envelope"]),
                knowledge_fingerprint_at_open=self.repos.knowledge.knowledge_fingerprint(), opened_at=self.d.clock()))
        answer = interrupt(payload)
        # Resumed: this node re-executed from the top, so payload["allowed_actions"] reflects the current knowledge.
        if not isinstance(answer, dict) or answer.get("interrupt_id") != payload["interrupt_id"]:
            raise GuardViolation("resume value does not match the pending review", code="INVALID_RESUME")
        action = answer.get("action")
        iid = payload["interrupt_id"]
        recorded = self.repos.decisions.get_decision_by_interrupt(run_id, iid)  # crash recovery: already written
        if action not in payload["allowed_actions"] and not (recorded and recorded.decision.value == action):
            raise GuardViolation(f"action {action!r} is not allowed for this review", code="INVALID_RESUME")
        rationale = str(answer.get("rationale") or "").strip()
        if len(rationale) < RATIONALE_MIN_CHARS:
            raise GuardViolation("rationale too short", code="INVALID_RESUME")
        action = ManualReviewAction(action)
        seq = self._decision_seq(run_id, iid)
        grants = action in (ManualReviewAction.RETRY_RETRIEVAL, ManualReviewAction.REGENERATE)
        decision = ManagerDecision(run_id=run_id, decision_seq=seq, kind=DecisionKind.MANUAL_REVIEW, decision=action,
                                   review_seq=review_seq, rationale=rationale, actor_id=str(answer.get("actor_id") or ""),
                                   interrupt_id=iid, grants_new_budget=grants, decided_at=self.d.clock())
        new_budget = None
        if grants:
            new_budget = GenerationBudget(run_id=run_id, budget_seq=int(state["budget_seq"]) + 1,
                                          max_attempts=self._max_attempts(state),
                                          granted_by=BudgetGrant.MANUAL_REVIEW_RETRY, granted_by_decision_seq=seq,
                                          granted_at=self.d.clock())
        self.repos.decisions.record_manual_review_outcome(decision, resolved_at=self.d.clock(), new_budget=new_budget)
        summary = {"decision_seq": seq, "kind": "manual_review", "decision": action.value, "review_seq": review_seq,
                   "actor_id": decision.actor_id, "rationale": rationale, "interrupt_id": iid}
        review = {**payload, "outcome": action.value, "decision_seq": seq}
        base = {"review_seq": review_seq, "decision_seq": seq, "manager_decision": summary, "manual_review": review,
                "selected_scenario_id": None, "_event_detail": {"reason": reason.value, "action": action.value}}
        if action == ManualReviewAction.CLOSE:
            self._transition(run_id, WorkflowStatus.CLOSED)
            return {"route": "close", **base, "workflow_status": WorkflowStatus.CLOSED.value}
        if action == ManualReviewAction.ESCALATE:
            self._transition(run_id, WorkflowStatus.ESCALATED)
            return {"route": "escalate", **base, "workflow_status": WorkflowStatus.ESCALATED.value}
        retries = int(state["manual_review_retries_used"]) + 1
        self._transition(run_id, WorkflowStatus.IN_PROGRESS)
        self.repos.runs.update_progress(run_id, budget_seq=new_budget.budget_seq, attempt_in_budget=0,
                                        manual_review_retries_used=retries)
        trigger = (GenerationTrigger.MANUAL_REVIEW_REGENERATE if action == ManualReviewAction.REGENERATE
                   else GenerationTrigger.MANUAL_REVIEW_RETRY_RETRIEVAL)
        return {"route": action.value, **base, "budget_seq": new_budget.budget_seq, "attempt_in_budget": 0,
                "manual_review_retries_used": retries, "pending_generation_trigger": trigger.value,
                "workflow_status": WorkflowStatus.IN_PROGRESS.value}

    # ---- Controlled Error (control node) ---------------------------------------------------------------------
    def controlled_error(self, state: dict) -> dict:
        run_id = state["run_id"]
        error = state.get("error") or {"code": "UNEXPECTED_ERROR", "message": "unknown failure",
                                       "node": NodeName.CONTROLLED_ERROR.value, "step": 0}
        self.repos.audit.record_error(RunError(run_id=run_id, step=int(error["step"]), node=NodeName(error["node"]),
                                               error_code=str(error["code"])[:80], message=str(error["message"])[:2000],
                                               created_at=self.d.clock()))
        if self._status(run_id) not in TERMINAL_STATUSES:
            self._transition(run_id, WorkflowStatus.FAILED)
        return {"route": "end", "workflow_status": WorkflowStatus.FAILED.value, "selected_scenario_id": None}

