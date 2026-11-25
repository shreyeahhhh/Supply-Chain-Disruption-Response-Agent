"""Thin HTTP routes for resolution, approval, and outcome feedback."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, status

from models.api_models import ApprovalRequest, FeedbackRequest, OrderRequest
from services import feedback_service, workflow_service

workflow_router = APIRouter()


def _translate_error(error: workflow_service.WorkflowServiceError) -> HTTPException:
    """Translate service-layer failures into stable HTTP responses."""
    if isinstance(error, workflow_service.PendingApprovalNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error))
    if isinstance(error, workflow_service.WorkflowConflictError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error))
    if isinstance(error, workflow_service.WorkflowInputError):
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        )
    if isinstance(error, workflow_service.WorkflowUnavailableError):
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        )
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=str(error),
    )


@workflow_router.post("/resolve", tags=["Workflow"])
async def resolve(request: OrderRequest) -> dict[str, Any]:
    """Run an order through the disruption-resolution workflow."""
    try:
        return workflow_service.resolve_workflow(
            order=request.order,
            order_id=request.order_id,
            replay_mode=request.replay_mode,
        )
    except workflow_service.WorkflowServiceError as error:
        raise _translate_error(error) from error


@workflow_router.post("/approve/{thread_id}", tags=["Workflow"])
async def approve(thread_id: str, request: ApprovalRequest) -> dict[str, Any]:
    """Resume a paused workflow with a human decision."""
    try:
        return workflow_service.approve_workflow(
            thread_id,
            approved=request.approved,
            action=request.action,
            reviewer=request.reviewer,
        )
    except workflow_service.WorkflowServiceError as error:
        raise _translate_error(error) from error


@workflow_router.post("/feedback", tags=["Retraining"])
async def feedback(request: FeedbackRequest) -> dict[str, Any]:
    """Persist an actual outcome for later model retraining."""
    path = feedback_service.record_outcome(
        order_id=request.order_id,
        recommended_action=request.recommended_action,
        actual_action=request.actual_action,
        actual_delay_days=request.actual_delay_days,
        actual_cost_usd=request.actual_cost_usd,
        predicted_cost_usd=request.predicted_cost_usd,
        notes=request.notes,
    )
    return {"status": "recorded", "path": str(path)}
