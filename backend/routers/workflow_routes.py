"""Disruption-response workflow endpoints (plan §11.2), built on ``graph/runner.py``.

Every write goes through the runner (and so through graph routing, node re-validation and the database
triggers). No endpoint writes scenarios, decisions, selections or reports directly. Operations on one run
are serialised with a per-run lock, so two concurrent submissions for the same pause cannot both resume
it: the second sees no pending interrupt and gets 409.
"""

from __future__ import annotations

import threading
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile, status

from graph.runner import WorkflowRunner
from models.api_models import (
    CaseSubmissionResponse,
    ConsultationRequest,
    ErrorResponse,
    ManagerDecisionRequest,
    ManualReviewRequest,
    RunDetail,
    RunSummary,
)
from models.domain import ReviewConsultation, User
from models.enums import Role, WorkflowStatus
from models.ids import is_valid_run_id
from persistence.errors import ConflictingWriteError, ConstraintViolationError, RecordNotFoundError
from routers import views
from graph.errors import DuplicateCaseReference
from routers.errors import ApiError
from routers.security import ALL_ROLES, MANAGERS, SUBMITTERS, require_roles

router = APIRouter(tags=["Workflow"])
ERRORS = {401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse},
          409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}}


class RunLocks:
    def __init__(self):
        self._guard = threading.Lock()
        self._locks: dict[str, threading.Lock] = defaultdict(threading.Lock)

    def __call__(self, run_id: str) -> threading.Lock:
        with self._guard:
            return self._locks[run_id]


def _runner(request: Request) -> WorkflowRunner:
    return request.app.state.runner


def _known_run(request: Request, run_id: str):
    if not is_valid_run_id(run_id):
        raise ApiError(404, "not_found", "unknown run")
    try:
        return request.app.state.repos.runs.get_run(run_id)
    except RecordNotFoundError:
        raise ApiError(404, "not_found", "unknown run") from None


# ---- submission ------------------------------------------------------------------------------------
@router.post("/cases", status_code=status.HTTP_201_CREATED, response_model=CaseSubmissionResponse, responses=ERRORS,
             summary="Submit a disruption signal (.json, at most 64 KB) and run the workflow to its first pause")
def submit_case(request: Request, file: UploadFile = File(...),
                user: User = Depends(require_roles(SUBMITTERS))) -> CaseSubmissionResponse:
    limit = request.app.state.settings.max_upload_bytes
    content = file.file.read(limit + 1)  # capped read: never buffers more than limit + 1 bytes
    runner = _runner(request)
    try:
        snap = runner.start(content=content, filename=file.filename or "", content_type=file.content_type or "",
                            actor_id=user.user_id)
    except DuplicateCaseReference as dup:  # no run was created; point the caller at the run holding the reference
        raise ApiError(409, "duplicate_case_reference", str(dup), run_id=dup.existing_run_id,
                       details=[{"code": "DUPLICATE_CASE_REFERENCE", "field": "case_id",
                                 "existing_status": dup.existing_status}]) from None
    error = snap.values.get("error") or {}
    if snap.status == WorkflowStatus.FAILED.value and error.get("node") == "signal_intake":
        raise ApiError(422, "invalid_input", error.get("message") or "the signal was rejected",
                       details=[{"code": error.get("code"), "field": None}], run_id=snap.run_id)
    detail = views.run_detail(runner, request.app.state.repos, snap.run_id)
    return CaseSubmissionResponse(run_id=snap.run_id, status=snap.status, pending_action=detail.pending_action,
                                  case_id=detail.case_id, current_node=detail.current_node)


# ---- reads -----------------------------------------------------------------------------------------
@router.get("/runs", response_model=list[RunSummary], responses=ERRORS, summary="List recent runs")
def list_runs(request: Request, status_filter: WorkflowStatus | None = Query(default=None, alias="status"),
              case_id: str | None = Query(default=None, max_length=64), limit: int = Query(default=50, ge=1, le=200),
              offset: int = Query(default=0, ge=0, le=800),
              _: User = Depends(require_roles(ALL_ROLES))) -> list[RunSummary]:
    repos = request.app.state.repos
    runs = (repos.runs.list_runs_for_case(case_id) if case_id
            else repos.runs.list_runs(status=status_filter, limit=offset + limit))
    if case_id and status_filter:
        runs = [r for r in runs if r.status == status_filter]
    return [views.run_summary(r, None, repos) for r in runs[offset:offset + limit]]


@router.get("/runs/{run_id}", response_model=RunDetail, responses=ERRORS,
            summary="Run status, case, evidence, scenarios with checks, comparison and the pending action")
def get_run(request: Request, run_id: str, _: User = Depends(require_roles(ALL_ROLES))) -> RunDetail:
    _known_run(request, run_id)
    return views.run_detail(_runner(request), request.app.state.repos, run_id)


@router.get("/runs/{run_id}/history", responses=ERRORS,
            summary="Node events, budgets, attempts, decisions, review cases, consultations and errors")
def get_history(request: Request, run_id: str, _: User = Depends(require_roles(ALL_ROLES))) -> dict:
    _known_run(request, run_id)
    return views.history(request.app.state.repos, run_id)


@router.get("/runs/{run_id}/report", responses=ERRORS,
            summary="The evidence-linked final report; 404 unless the run is completed after manager approval")
def get_report(request: Request, run_id: str, _: User = Depends(require_roles(ALL_ROLES))) -> dict:
    run = _known_run(request, run_id)
    repos = request.app.state.repos
    if run.status != WorkflowStatus.COMPLETED:
        raise ApiError(404, "report_not_available", f"no report: the run is {run.status.value}", run_id=run_id)
    try:
        report = repos.reports.get_report(run_id)
    except RecordNotFoundError:
        raise ApiError(404, "report_not_available", "no report exists for this run", run_id=run_id) from None
    return {"run_id": run_id, "selected_scenario_id": report.selected_scenario_id,
            "approval_decision_seq": report.approval_decision_seq, "created_at": report.created_at.isoformat(),
            "report": report.report}


# ---- decisions -----------------------------------------------------------------------------------------
@router.post("/runs/{run_id}/decision", response_model=RunDetail, responses=ERRORS,
             summary="Manager decision at the approval pause: approve a feasible scenario, reject, or request changes")
def decide(request: Request, run_id: str, body: ManagerDecisionRequest,
           user: User = Depends(require_roles(MANAGERS))) -> RunDetail:
    _known_run(request, run_id)
    with request.app.state.run_locks(run_id):
        _runner(request).decide(run_id, actor_id=user.user_id, decision=body.decision.value,
                                rationale=body.rationale, scenario_id=body.scenario_id)
        return views.run_detail(_runner(request), request.app.state.repos, run_id)


@router.post("/runs/{run_id}/manual-review", response_model=RunDetail, responses=ERRORS,
             summary="Manual-review decision: retry_retrieval, regenerate, close or escalate (if currently allowed)")
def manual_review(request: Request, run_id: str, body: ManualReviewRequest,
                  user: User = Depends(require_roles(MANAGERS))) -> RunDetail:
    _known_run(request, run_id)
    with request.app.state.run_locks(run_id):
        _runner(request).review(run_id, actor_id=user.user_id, action=body.action.value, rationale=body.rationale)
        return views.run_detail(_runner(request), request.app.state.repos, run_id)


@router.post("/runs/{run_id}/manual-review/consultations", status_code=status.HTTP_201_CREATED, responses=ERRORS,
             summary="Record a Domain Expert consultation on the open review case (advisory; the manager decides)")
def add_consultation(request: Request, run_id: str, body: ConsultationRequest,
                     user: User = Depends(require_roles(MANAGERS))) -> dict:
    _known_run(request, run_id)
    repos = request.app.state.repos
    with request.app.state.run_locks(run_id):
        case = repos.decisions.get_open_review_case(run_id)
        if case is None:
            raise ApiError(409, "conflict", "the run has no open manual-review case")
        try:
            expert = repos.reference.get_user(body.consulted_user_id)
        except RecordNotFoundError:
            expert = None
        if expert is None or expert.role != Role.DOMAIN_EXPERT or not expert.active:
            raise ApiError(422, "validation_error", "consulted_user_id must be an active domain expert")
        consultation = ReviewConsultation(run_id=run_id, review_seq=case.review_seq,
                                          consulted_user_id=expert.user_id, recorded_by=user.user_id,
                                          notes=body.notes, consulted_at=datetime.now(timezone.utc))
        try:
            repos.decisions.record_consultation(consultation)
        except ConflictingWriteError:
            raise ApiError(409, "conflict", "a different consultation with this expert is already recorded") from None
        except ConstraintViolationError:
            raise ApiError(409, "conflict", "the consultation is not allowed in the current review state") from None
    return {"run_id": run_id, "review_seq": case.review_seq, "consulted_user_id": expert.user_id,
            "recorded_by": user.user_id, "notes": body.notes}


# ---- Recovery Advisor (advisory; docs/design/recovery_advisor.md) ----------------------------------------
@router.post("/runs/{run_id}/recovery-analysis", status_code=status.HTTP_201_CREATED,
             responses={**ERRORS, 429: {"model": ErrorResponse}},
             summary="Analyse what would have to change for two compliant plans to exist, and what policy says about "
                     "it (further review for insufficient feasible scenarios only; changes nothing in the run)")
def recovery_analysis(request: Request, run_id: str, user: User = Depends(require_roles(MANAGERS))) -> dict:
    _known_run(request, run_id)
    with request.app.state.run_locks(run_id):
        snap = _runner(request).snapshot(run_id)
        try:
            return request.app.state.recovery_advisor.analyse(snap, actor_id=user.user_id)
        except ConstraintViolationError:
            raise ApiError(409, "conflict", "a recovery analysis is not allowed in the current review state",
                           run_id=run_id) from None


@router.get("/runs/{run_id}/recovery-analyses", responses=ERRORS,
            summary="Recovery analyses recorded for the run, newest first (read-only)")
def list_recovery_analyses(request: Request, run_id: str, _: User = Depends(require_roles(ALL_ROLES))) -> list[dict]:
    _known_run(request, run_id)
    return request.app.state.repos.recovery.list_for_run(run_id)
