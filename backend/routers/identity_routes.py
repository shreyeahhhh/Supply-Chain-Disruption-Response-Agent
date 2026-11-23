"""Demo identity endpoints for the frontend (additive, read-only; see docs/frontend_api_additions.md A1, A2).

* ``GET /me`` returns the user that the validated ``X-User-Id`` resolves to (same rules as every endpoint).
* ``GET /identities`` lists active seeded users so the login screen can offer a selector. It needs no identity
  and can be disabled with ``DEMO_IDENTITY_DIRECTORY=false``. It is identification for demonstration,
  **not authentication** (decision A9).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from models.api_models import ErrorResponse
from models.domain import User
from routers.errors import ApiError
from routers.security import current_user

router = APIRouter(tags=["Identity"])

NOTICE = ("Demonstration identification only. This is not authentication: anyone with access to this environment "
          "can select any identity.")


class IdentityView(BaseModel):
    user_id: str
    display_name: str
    role: str


class MeResponse(IdentityView):
    active: bool


class IdentitiesResponse(BaseModel):
    notice: str
    identities: list[IdentityView]


@router.get("/me", response_model=MeResponse, responses={401: {"model": ErrorResponse}},
            summary="The user that X-User-Id resolves to (identification, not authentication)")
def me(user: User = Depends(current_user)) -> MeResponse:
    return MeResponse(user_id=user.user_id, display_name=user.display_name, role=user.role.value, active=user.active)


@router.get("/identities", response_model=IdentitiesResponse, responses={404: {"model": ErrorResponse}},
            summary="Active demo users for the login selector (disabled with DEMO_IDENTITY_DIRECTORY=false)")
def identities(request: Request) -> IdentitiesResponse:
    if not request.app.state.settings.demo_identity_directory:
        raise ApiError(404, "not_found", "the demo identity directory is disabled")
    users = [u for u in request.app.state.repos.reference.list_users() if u.active]
    return IdentitiesResponse(notice=NOTICE, identities=[IdentityView(user_id=u.user_id, display_name=u.display_name,
                                                                      role=u.role.value) for u in users])
