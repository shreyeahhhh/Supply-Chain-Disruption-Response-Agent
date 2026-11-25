"""Response builders: read graph state and the database; never compute or decide anything."""

from __future__ import annotations

from typing import Any

from graph.runner import RunSnapshot, WorkflowRunner
from models.api_models import PendingAction, RunDetail, RunSummary
from models.domain import WorkflowRun
from models.enums import WorkflowStatus
from persistence.errors import RecordNotFoundError
from persistence.repositories import Repositories

TERMINAL = {"completed", "closed", "escalated", "failed"}


def run_summary(run: WorkflowRun, case_id: str | None, repos: Repositories | None = None) -> RunSummary:
    """Run identity and status, plus (A4) case fields copied from the stored disruption when ``repos`` is given."""
    case: dict = {}
    if repos is not None:
        try:
            d = repos.runs.get_disruption(run.run_id)
        except RecordNotFoundError:
            d = None  # rejected at Signal Intake: no disruption was stored
        if d is not None:
            case_id = d.case_id
            case = {"severity": d.severity.value, "disruption_type": d.disruption_type,
                    "affected_supplier_id": d.affected_supplier_id, "affected_item_id": d.affected_item_id,
                    "signal_date": d.signal_date.isoformat(), "required_by_date": d.required_by_date.isoformat(),
                    "required_demand_units": d.required_demand_units,
                    "affected_supplier_name": _name(repos.reference.get_supplier, d.affected_supplier_id, "name"),
                    "affected_item_description": _name(repos.reference.get_inventory_item, d.affected_item_id,
                                                       "description")}
    return RunSummary(run_id=run.run_id, case_id=case_id, status=run.status,
                      current_node=None if run.current_node is None else run.current_node.value,
                      submitted_by=run.submitted_by, created_at=run.created_at.isoformat(),
                      updated_at=run.updated_at.isoformat(), **case)


def _name(getter, key: str, attr: str) -> str | None:
    try:
        return getattr(getter(key), attr)
    except RecordNotFoundError:
        return None


def pending_action(runner: WorkflowRunner, snap: RunSnapshot) -> PendingAction | None:
    p = snap.pending
    if not p:
        return None
    if p["kind"] == "manager_approval":
        return PendingAction(kind="manager_approval", allowed_actions=tuple(p["allowed_decisions"]),
                             budget_seq=p["budget_seq"], attempt_in_budget=p["attempt_in_budget"],
                             feasible_scenario_ids=tuple(p["feasible_scenario_ids"]))
    # recomputed now (a knowledge correction made during the pause can enable retry_retrieval)
    return PendingAction(kind="manual_review", allowed_actions=tuple(runner.allowed_review_actions(snap.run_id)),
                         review_seq=p["review_seq"], reason_code=p["reason_code"], detail=p.get("detail") or {})


def run_detail(runner: WorkflowRunner, repos: Repositories, run_id: str) -> RunDetail:
    snap = runner.snapshot(run_id)
    run = repos.runs.get_run(run_id)
    v = snap.values
    checks: dict[str, list] = {}
    for c in v.get("constraint_results", []):
        checks.setdefault(c["scenario_id"], []).append(c)
    evidence_checks: dict[str, list] = {}
    for e in v.get("evidence_checks", []):
        evidence_checks.setdefault(e["scenario_id"], []).append(e)
    scenarios = [{**s, "checks": checks.get(s["scenario_id"], []),
                  "evidence_checks": evidence_checks.get(s["scenario_id"], [])} for s in v.get("scenarios", [])]
    assessment = v.get("evidence_assessment") or {}
    error = v.get("error")
    report_available = run.status == WorkflowStatus.COMPLETED and repos.reports_exists(run_id) \
        if hasattr(repos, "reports_exists") else run.status == WorkflowStatus.COMPLETED
    return RunDetail(
        **run_summary(run, None, repos).model_dump(),
        counters={"budget_seq": run.budget_seq, "attempt_in_budget": run.attempt_in_budget,
                  "total_generation_attempts": run.total_generation_attempts,
                  "manual_review_retries_used": run.manual_review_retries_used,
                  "max_scenario_attempts": run.max_scenario_attempts,
                  "max_manual_review_retries": run.max_manual_review_retries},
        case=v.get("case_input"),
        data_flags=v.get("data_flags", []),
        evidence={"retrieval_round": v.get("retrieval_round", 0), "overall": assessment.get("overall"),
                  "per_query": assessment.get("per_query", {}), "items": v.get("retrieved_evidence", []),
                  "index": v.get("index_metadata", {})},
        scenarios=scenarios,
        feasible_scenario_ids=v.get("feasible_scenario_ids", []),
        comparison=v.get("comparison"),
        pending_action=None if run.status.value in TERMINAL else pending_action(runner, snap),
        selected_scenario_id=v.get("selected_scenario_id"),
        manual_review=_public_review(v.get("manual_review")),
        error=None if not error else {"code": error.get("code"), "message": error.get("message"),
                                      "node": error.get("node")},
        report_available=report_available,
        config=run.config,
        supplier_context=v.get("supplier_context") or None,
    )


def report_exists(repos: Repositories, run_id: str) -> bool:
    try:
        repos.reports.get_report(run_id)
        return True
    except RecordNotFoundError:
        return False


def _public_review(review: dict | None) -> dict | None:
    if not review:
        return None
    return {k: review[k] for k in ("review_seq", "reason_code", "detail", "outcome", "decision_seq") if k in review}


def history(repos: Repositories, run_id: str) -> dict[str, Any]:
    h = repos.audit.get_history(run_id)
    dump = lambda items: [i.model_dump(mode="json") for i in items]  # noqa: E731
    return {"run": run_summary(h.run, None if h.disruption is None else h.disruption.case_id).model_dump(mode="json"),
            "node_events": dump(h.node_events), "errors": dump(h.errors), "generation_budgets": dump(h.budgets),
            "generation_attempts": dump(h.attempts), "decisions": dump(h.decisions),
            "review_cases": dump(h.review_cases), "consultations": dump(h.consultations),
            "recovery_analyses": repos.recovery.list_for_run(run_id)}
