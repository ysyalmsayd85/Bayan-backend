"""Use Case: Check whether a user has a specific permission.

BAYAN AUTH MIGRATION — Phase 8, Batch 8.A
──────────────────────────────────────────
Verifies that a user possesses a given RBAC permission code before
allowing an action to proceed.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

from .permission_service import PermissionService

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class CheckPermissionInput:
    """Parameters for checking a permission.

    user_id:
        The user to check.
    permission_code:
        The permission code to verify, e.g. ``"book.upload"``.
    """

    user_id: UserId
    permission_code: str


@dataclass(frozen=True, slots=True, kw_only=True)
class CheckPermissionOutput:
    """Permission check result.

    has_permission:
        ``True`` when the user holds the requested permission.
    """

    has_permission: bool


class CheckPermissionUseCase:
    """Check if a user holds a given permission.

    Flow
    ----
    1. Delegate to ``PermissionService.has_permission``.
    2. Return the boolean result.
    """

    def __init__(self, permission_service: PermissionService) -> None:
        self._permission_service = permission_service

    async def __call__(
        self,
        input_dto: CheckPermissionInput,
    ) -> Result[CheckPermissionOutput, AppError]:
        result = await self._permission_service.has_permission(
            input_dto.user_id,
            input_dto.permission_code,
        )
        match result:
            case Ok(has_it):
                return Ok(CheckPermissionOutput(has_permission=has_it))
            case Err(err):
                return Err(err)
        return Err(AppError.INTERNAL)
