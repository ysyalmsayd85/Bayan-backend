"""FastAPI dependencies for RBAC permission checking.

BAYAN AUTH MIGRATION — Phase 9, Batch 9.B
──────────────────────────────────────────
Provides ``require_permission`` for endpoint/route-level authorization.
"""

from __future__ import annotations

import logging

from fastapi import Depends, HTTPException, status

from application.ports.repositories.role_repo import RoleRepo
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import get_role_repo
from shared.ids import UserId
from shared.result import Err, Ok

logger = logging.getLogger("bayan.api.rbac_deps")


async def _check_permission(
    permission_code: str,
    current_user: UserId,
    role_repo: RoleRepo,
) -> None:
    """Inner check — reject if the user lacks *permission_code*."""
    result = await role_repo.get_user_permissions(current_user)
    match result:
        case Ok(codes):
            if permission_code not in codes:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Missing required permission: {permission_code}",
                )
        case Err(err):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Failed to check permissions: {err}",
            )


def require_permission(
    permission_code: str,
) -> Depends:
    """Dependency factory: reject the request if the user lacks *permission_code*.

    Usage::

        @router.get("/admin/secrets")
        async def admin_only(
            _: None = Depends(require_permission("admin.stats")),  # noqa: B008
        ): ...

    Returns
    -------
    A FastAPI dependency that injects ``get_current_user`` + ``get_role_repo``.
    """

    async def _dependency(
        current_user: UserId = Depends(get_current_user),
        role_repo: RoleRepo = Depends(get_role_repo),
    ) -> None:
        await _check_permission(permission_code, current_user, role_repo)

    return _dependency
