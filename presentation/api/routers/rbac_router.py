"""HTTP router for RBAC management endpoints.

BAYAN AUTH MIGRATION — Phase 9, Batch 9.D
──────────────────────────────────────────
GET    /roles          — list all roles
POST   /roles/assign   — assign a role to a user
POST   /roles/revoke   — revoke a role from a user
GET    /permissions    — list permissions for current user
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from application.use_cases.auth.assign_role_use_case import (
    AssignRoleInput,
    AssignRoleUseCase,
)
from application.use_cases.auth.list_roles_use_case import (
    ListRolesInput,
    ListRolesUseCase,
)
from application.use_cases.auth.permission_service import PermissionService
from application.use_cases.auth.revoke_role_use_case import (
    RevokeRoleInput,
    RevokeRoleUseCase,
)
from presentation.api.auth import require_admin_permission
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import (
    get_assign_role_use_case,
    get_list_roles_use_case,
    get_permission_service,
    get_revoke_role_use_case,
    http_error,
)
from shared.ids import RoleId, UserId

logger = logging.getLogger("bayan.api.rbac")

router = APIRouter(prefix="/roles", tags=["roles"])


@router.get("")
async def list_roles(
    list_uc: ListRolesUseCase = Depends(get_list_roles_use_case),
    _admin: None = Depends(require_admin_permission("role.manage", "admin.users")),
) -> dict:
    """List every RBAC role in the system."""
    result = await list_uc(ListRolesInput())
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return {"roles": [{"id": r.id, "name": r.name, "slug": r.slug, "description": r.description} for r in output.roles]}


class _AssignRoleBody(BaseModel):
    """Request body for POST /roles/assign."""

    user_id: str
    role_id: int


class _RevokeRoleBody(BaseModel):
    """Request body for POST /roles/revoke."""

    user_id: str
    role_id: int


@router.post("/assign", status_code=200)
async def assign_role(
    body: _AssignRoleBody,
    assign_uc: AssignRoleUseCase = Depends(get_assign_role_use_case),
    current_user: UserId = Depends(get_current_user),
    _admin: None = Depends(require_admin_permission("role.manage", "admin.users")),
) -> dict:
    """Assign a role to a user (admin only)."""
    result = await assign_uc(
        AssignRoleInput(
            user_id=UserId(body.user_id),
            role_id=RoleId(body.role_id),
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return {"was_assigned": result.unwrap().was_assigned}


@router.post("/revoke", status_code=200)
async def revoke_role(
    body: _RevokeRoleBody,
    revoke_uc: RevokeRoleUseCase = Depends(get_revoke_role_use_case),
    current_user: UserId = Depends(get_current_user),
    _admin: None = Depends(require_admin_permission("role.manage", "admin.users")),
) -> dict:
    """Revoke a role from a user (admin only)."""
    result = await revoke_uc(
        RevokeRoleInput(
            user_id=UserId(body.user_id),
            role_id=RoleId(body.role_id),
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return {"was_revoked": result.unwrap().was_revoked}


@router.get("/permissions")
async def my_permissions(
    current_user: UserId = Depends(get_current_user),
    perm_service: PermissionService = Depends(get_permission_service),
) -> dict:
    """Return all permission codes granted to the current user."""
    result = await perm_service.get_permissions(current_user)
    if result.is_err():
        raise http_error(result.unwrap_err())
    return {"permissions": result.unwrap()}
