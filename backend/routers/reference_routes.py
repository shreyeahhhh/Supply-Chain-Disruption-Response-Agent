"""Master data for the frontend (additive, read-only; docs/frontend_api_additions.md A3).

Returns suppliers, inventory items and logistics options exactly as stored (imported by T8). Nothing is computed.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from models.api_models import ErrorResponse
from models.domain import User
from routers.security import ALL_ROLES, require_roles

router = APIRouter(tags=["Reference data"])


@router.get("/reference", responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
            summary="Suppliers, inventory items and logistics options as stored in master data")
def reference(request: Request, _: User = Depends(require_roles(ALL_ROLES))) -> dict:
    r = request.app.state.repos.reference
    return {
        "suppliers": [s.model_dump(mode="json") for s in r.list_suppliers()],
        "inventory_items": [i.model_dump(mode="json") for i in r.list_inventory_items()],
        "logistics_options": [o.model_dump(mode="json") for o in r.list_logistics_options()],
    }
