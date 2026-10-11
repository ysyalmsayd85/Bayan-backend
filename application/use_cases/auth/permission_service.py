"""Permission service — check user permissions via RBAC roles.

BAYAN AUTH MIGRATION — Phase 8, Batch 8.A
──────────────────────────────────────────
Provides a reusable ``PermissionService`` that other use cases and
presentation layers can depend on for declarative permission checks.
"""

from __future__ import annotations

import logging

from application.ports.repositories.role_repo import RoleRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


class PermissionService:
    """Check whether a user holds a given permission via their roles.

    Permissions are resolved from the database on every call.
    """

    def __init__(self, role_repo: RoleRepo) -> None:
        self._role_repo = role_repo

    async def has_permission(
        self,
        user_id: UserId,
        permission_code: str,
    ) -> Result[bool, AppError]:
        """Return ``True`` when *user_id* has *permission_code*.

        Parameters
        ----------
        user_id:
            The central user to check.
        permission_code:
            The permission code string, e.g. ``"book.upload"``.

        Returns
        -------
        ``Ok(bool)``
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        result = await self._role_repo.get_user_permissions(user_id)
        match result:
            case Ok(codes):
                return Ok(permission_code in codes)
            case Err(err):
                return Err(err)
        return Err(AppError.INTERNAL)

    async def get_permissions(
        self,
        user_id: UserId,
    ) -> Result[list[str], AppError]:
        """Return all permission codes granted to *user_id*."""
        return await self._role_repo.get_user_permissions(user_id)
