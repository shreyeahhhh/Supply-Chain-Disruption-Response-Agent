"""HTTP request/response models (T10 endpoints; models added in T10 are additive).

There is deliberately no free-text ``action`` field anywhere: a manager can only
approve a scenario id, reject, or request changes (BRD sections 5.2 and 13).
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from models.enums import ApprovalDecision, ManualReviewAction, WorkflowStatus

Rationale = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=2000)]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ManagerDecisionRequest(_Request):
    decision: ApprovalDecision
    scenario_id: Annotated[str, StringConstraints(min_length=1, max_length=200)] | None = None
    rationale: Rationale

    @model_validator(mode="after")
    def _scenario(self):
        if self.decision == ApprovalDecision.APPROVE and not self.scenario_id:
            raise ValueError("approve requires scenario_id")
        return self


class ManualReviewRequest(_Request):
    action: ManualReviewAction
    rationale: Rationale


class PendingAction(BaseModel):
    kind: Annotated[str, StringConstraints(pattern=r"^(manager_approval|manual_review)$")]
    allowed_actions: tuple[str, ...]
    # T10 additions (optional): what the decision applies to
    budget_seq: int | None = None
    attempt_in_budget: int | None = None
    feasible_scenario_ids: tuple[str, ...] | None = None
    review_seq: int | None = None
    reason_code: str | None = None
    detail: dict[str, Any] | None = None


class CaseSubmissionResponse(BaseModel):
    run_id: str
    status: WorkflowStatus
    pending_action: PendingAction | None = None
    case_id: str | None = None
    current_node: str | None = None


class ErrorResponse(BaseModel):
    error_code: str
    message: str  # never a stack trace
    details: list[dict[str, Any]] | None = None  # e.g. field locations of a validation error (no input values)
    run_id: str | None = None  # set when a run was created but its input was rejected by Signal Intake


# ---- T10 additions ------------------------------------------------------------------------------
class ConsultationRequest(_Request):
    consulted_user_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.-]{1,64}$")]
    notes: Rationale


class QuestionRequest(_Request):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
    as_of: date | None = None  # validity date for the documents; defaults to today (UTC)


class Citation(BaseModel):
    chunk_id: str
    doc_id: str
    doc_name: str
    version: int
    doc_type: str
    page: int
    section_id: str
    score: float
    approval_status: str
    evidence_status: str


class QuestionResponse(BaseModel):
    question: str
    status: Annotated[str, StringConstraints(pattern=r"^(Evidenced|Not Evidenced|Insufficient Evidence)$")]
    answer: str | None
    statements: list[dict[str, Any]]
    citations: list[Citation]
    excluded_sources: list[dict[str, Any]]
    reason: str | None
    as_of: date
    index_build_id: str | None
    model: str | None
    llm_called: bool
    usage: dict[str, Any] = {}


class RunSummary(BaseModel):
    run_id: str
    case_id: str | None
    status: WorkflowStatus
    current_node: str | None
    submitted_by: str
    created_at: str
    updated_at: str
    # A4 (docs/frontend_api_additions.md): optional case fields copied from the stored disruption / master data
    severity: str | None = None
    disruption_type: str | None = None
    affected_supplier_id: str | None = None
    affected_supplier_name: str | None = None
    affected_item_id: str | None = None
    affected_item_description: str | None = None
    signal_date: str | None = None
    required_by_date: str | None = None
    required_demand_units: int | None = None


class RunDetail(RunSummary):
    counters: dict[str, int]
    case: dict[str, Any] | None
    data_flags: list[dict[str, Any]]
    evidence: dict[str, Any]
    scenarios: list[dict[str, Any]]
    feasible_scenario_ids: list[str]
    comparison: dict[str, Any] | None
    pending_action: PendingAction | None
    selected_scenario_id: str | None
    manual_review: dict[str, Any] | None
    error: dict[str, Any] | None
    report_available: bool
    config: dict[str, Any]
    # A5 (docs/frontend_api_additions.md): the Supplier Context node's stored output; null before that node ran
    supplier_context: dict[str, Any] | None = None


class KnowledgeSourceView(BaseModel):
    doc_id: str
    version: int
    name: str
    doc_type: str
    approval_status: str
    approved_by: str | None
    effective_date: date
    review_due_date: date
    expiry_date: date | None
    validity: str  # T5 validity on as_of: usable | superseded | stale_review_expired | expired | ...
    indexed: bool  # part of the active index build


class KnowledgeSourcesResponse(BaseModel):
    as_of: date
    active_index_build: dict[str, Any] | None
    sources: list[KnowledgeSourceView]
