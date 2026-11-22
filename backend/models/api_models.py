"""HTTP request/response models. Endpoints using them arrive in T10.

There is deliberately no free-text ``action`` field anywhere: a manager can only
approve a scenario id, reject, or request changes (BRD sections 5.2 and 13).
"""

from __future__ import annotations

from typing import Annotated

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


class CaseSubmissionResponse(BaseModel):
    run_id: str
    status: WorkflowStatus
    pending_action: PendingAction | None = None


class ErrorResponse(BaseModel):
    error_code: str
    message: str  # never a stack trace
