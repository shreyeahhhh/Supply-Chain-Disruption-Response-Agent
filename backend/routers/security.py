"""Identity and role-based authorization (plan §11.1, decision A9).

Every endpoint except ``/health`` requires the ``X-User-Id`` header. The value is never trusted as given:
* it must match the identifier format (otherwise 401);
* it is resolved against the ``users`` table **on every request** (no caching), and the user must exist
  and be active (otherwise 401);
* the user's stored role, never a client-supplied role, must be allowed for the endpoint (otherwise 403).

Limitation (documented, A9): this is a local demonstration identity mechanism, not authentication. Any
client that knows a valid user id can claim it. Production use requires real authentication (for example
OIDC or signed tokens) in front of this dependency; the role checks would stay unchanged.
"""

from __future__ import annotations

import re

from fastapi import Depends, Header, Request

from models.domain import User
from models.enums import Role
from persistence.errors import RecordNotFoundError
from routers.errors import ApiError

_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")

ALL_ROLES = frozenset(Role)
SUBMITTERS = frozenset({Role.BUSINESS_USER, Role.SUPPLY_CHAIN_MANAGER})
MANAGERS = frozenset({Role.SUPPLY_CHAIN_MANAGER})
ADMINS = frozenset({Role.ADMINISTRATOR})


def current_user(request: Request, x_user_id: str | None = Header(default=None, alias="X-User-Id")) -> User:
    if not x_user_id:
        raise ApiError(401, "unauthenticated", "the X-User-Id header is required")
    if not _ID_RE.fullmatch(x_user_id):
        raise ApiError(401, "unauthenticated", "the X-User-Id header is not a valid user identifier")
    try:
        user = request.app.state.repos.reference.get_user(x_user_id)
    except RecordNotFoundError:
        raise ApiError(401, "unauthenticated", "unknown user") from None
    if not user.active:
        raise ApiError(401, "unauthenticated", "the user is inactive")
    return user


def require_roles(roles: frozenset[Role]):
    def dependency(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise ApiError(403, "forbidden", f"role {user.role.value} is not permitted for this operation")
        return user

    return dependency
