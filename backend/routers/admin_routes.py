"""Administration and knowledge-approval endpoints (docs/design/admin_and_expert.md).

Roles are enforced on every route and again by database triggers. Identity remains identification, not
authentication (README "Security model").
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from models.api_models import ErrorResponse
from models.domain import User
from models.enums import Role
from routers.errors import ApiError
from routers.security import ADMINS, require_roles
from services.admin_service import AdminError
from services.knowledge_approval import KnowledgeDecisionError

admin_router = APIRouter(prefix="/admin", tags=["Administration"])
knowledge_gov_router = APIRouter(prefix="/knowledge", tags=["Knowledge approval"])
ERRORS = {401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse},
          409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}}
EXPERTS = frozenset({Role.DOMAIN_EXPERT})
GOVERNANCE_READERS = frozenset({Role.DOMAIN_EXPERT, Role.ADMINISTRATOR, Role.COMPLIANCE_REVIEWER})
AUDIT_READERS = frozenset({Role.ADMINISTRATOR, Role.COMPLIANCE_REVIEWER})

Reason = Field(min_length=10, max_length=500)


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class UserCreate(_Body):
    user_id: str = Field(min_length=1, max_length=64)
    display_name: str = Field(min_length=1, max_length=120)
    role: Role
    reason: str = Reason


class UserUpdate(_Body):
    role: Role | None = None
    active: bool | None = None
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    reason: str = Reason


class SettingsUpdate(_Body):
    values: dict[str, Any]
    reason: str = Reason


class DecisionBody(_Body):
    reason: str = Reason


def _admin(request: Request):
    return request.app.state.admin_service


def _knowledge(request: Request):
    return request.app.state.knowledge_approval


def _raise(exc: AdminError | KnowledgeDecisionError):
    raise ApiError(exc.status, exc.code, str(exc)) from None


# ---- users -----------------------------------------------------------------------------------------------------------
@admin_router.get("/users", responses=ERRORS, summary="All users (never deleted; inactive users are listed too)")
def list_users(request: Request, _: User = Depends(require_roles(ADMINS))) -> list[dict]:
    return _admin(request).list_users()


@admin_router.post("/users", status_code=201, responses=ERRORS, summary="Add a user (reason required)")
def create_user(request: Request, body: UserCreate, user: User = Depends(require_roles(ADMINS))) -> dict:
    try:
        return _admin(request).create_user(actor_id=user.user_id, user_id=body.user_id, display_name=body.display_name,
                                           role=body.role.value, reason=body.reason)
    except AdminError as exc:
        _raise(exc)


@admin_router.patch("/users/{user_id}", responses=ERRORS,
                    summary="Change a user's role, name or active state (not your own role or state; reason required)")
def update_user(request: Request, user_id: str, body: UserUpdate, user: User = Depends(require_roles(ADMINS))) -> dict:
    try:
        return _admin(request).update_user(actor_id=user.user_id, user_id=user_id, reason=body.reason,
                                           role=None if body.role is None else body.role.value, active=body.active,
                                           display_name=body.display_name)
    except AdminError as exc:
        _raise(exc)


# ---- settings --------------------------------------------------------------------------------------------------------
@admin_router.get("/settings", responses=ERRORS, summary="Approved model and workflow settings with allowed values")
def get_settings(request: Request, _: User = Depends(require_roles(ADMINS))) -> dict:
    return _admin(request).current()


@admin_router.put("/settings", responses=ERRORS,
                  summary="Change approved settings (new version; applies to new runs and later model calls)")
def put_settings(request: Request, body: SettingsUpdate, user: User = Depends(require_roles(ADMINS))) -> dict:
    try:
        return _admin(request).change_settings(actor_id=user.user_id, values=body.values, reason=body.reason)
    except AdminError as exc:
        _raise(exc)


@admin_router.get("/settings/history", responses=ERRORS, summary="Every settings version, newest first")
def settings_history(request: Request, _: User = Depends(require_roles(ADMINS))) -> list[dict]:
    return [{k: v for k, v in r.items() if k != "values_json"}
            for r in request.app.state.repos.governance.settings_history()]


@admin_router.get("/events", responses=ERRORS, summary="Administration history (users and settings), newest first")
def admin_events(request: Request, _: User = Depends(require_roles(AUDIT_READERS))) -> list[dict]:
    return [{k: v for k, v in r.items() if k not in ("before_json", "after_json")}
            for r in request.app.state.repos.governance.admin_events()]


# ---- knowledge approval ----------------------------------------------------------------------------------------------
@knowledge_gov_router.get("/drafts", responses=ERRORS, summary="Draft document versions and their approval status")
def list_drafts(request: Request, _: User = Depends(require_roles(GOVERNANCE_READERS))) -> list[dict]:
    return _knowledge(request).list_drafts()


@knowledge_gov_router.get("/drafts/{doc_id}/{version}/preview", responses=ERRORS,
                          summary="The text NEXUS would index for a draft, section by section")
def preview_draft(request: Request, doc_id: str, version: int,
                  _: User = Depends(require_roles(GOVERNANCE_READERS))) -> dict:
    try:
        return _knowledge(request).preview(doc_id, version)
    except KnowledgeDecisionError as exc:
        _raise(exc)


@knowledge_gov_router.post("/drafts/{doc_id}/{version}/approve", responses=ERRORS,
                           summary="Approve a draft (Domain Expert, not its preparer); rebuilds the index")
def approve_draft(request: Request, doc_id: str, version: int, body: DecisionBody,
                  user: User = Depends(require_roles(EXPERTS))) -> dict:
    try:
        return _knowledge(request).approve(doc_id, version, actor_id=user.user_id, reason=body.reason)
    except KnowledgeDecisionError as exc:
        _raise(exc)


@knowledge_gov_router.post("/drafts/{doc_id}/{version}/reject", responses=ERRORS,
                           summary="Reject a draft (Domain Expert); it stays out of the index")
def reject_draft(request: Request, doc_id: str, version: int, body: DecisionBody,
                 user: User = Depends(require_roles(EXPERTS))) -> dict:
    try:
        return _knowledge(request).reject(doc_id, version, actor_id=user.user_id, reason=body.reason)
    except KnowledgeDecisionError as exc:
        _raise(exc)


@knowledge_gov_router.post("/sources/{doc_id}/{version}/retire", responses=ERRORS,
                           summary="Retire an approved version (Domain Expert); rebuilds the index")
def retire_source(request: Request, doc_id: str, version: int, body: DecisionBody,
                  user: User = Depends(require_roles(EXPERTS))) -> dict:
    try:
        return _knowledge(request).retire(doc_id, version, actor_id=user.user_id, reason=body.reason)
    except KnowledgeDecisionError as exc:
        _raise(exc)


@knowledge_gov_router.get("/decisions", responses=ERRORS, summary="Knowledge decisions, newest first")
def knowledge_decisions(request: Request, _: User = Depends(require_roles(GOVERNANCE_READERS))) -> list[dict]:
    return _knowledge(request).decisions()
