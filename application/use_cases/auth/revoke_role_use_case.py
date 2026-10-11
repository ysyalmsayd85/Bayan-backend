"""Use Case: Revoke a role from a user.

BAYAN AUTH MIGRATION — Phase 8, Batch 8.B
──────────────────────────────────────────
Removes a previously assigned role from a central user.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.repositories.role_repo import RoleRepo
from shared.errors import AppError
from shared.ids import RoleId, UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class RevokeRoleInput:
    """Parameters for revoking a role.

    user_id:
        The user to revoke the role from.
    role_id:
        The role to revoke (by ID).
    """

    user_id: UserId
    role_id: RoleId


@dataclass(frozen=True, slots=True, kw_only=True)
class RevokeRoleOutput:
    """Successful role revocation.

    was_revoked:
        ``True`` when the role was removed.
        ``False`` when the user did not have the role (idempotent).
    """

    was_revoked: bool


class RevokeRoleUseCase:
    """Revoke a role from a user.

    Flow
    ----
    1. Verify the role exists via ``RoleRepo.get_by_id``.
    2. Revoke via ``RoleRepo.revoke_role_from_user`` (idempotent).
    """

    def __init__(self, role_repo: RoleRepo) -> None:
        self._role_repo = role_repo

    async def __call__(
        self,
        input_dto: RevokeRoleInput,
    ) -> Result[RevokeRoleOutput, AppError]:
        role_result = await self._role_repo.get_by_id(input_dto.role_id)
        match role_result:
            case Ok(_):
                pass
            case Err(err) if err is AppError.NOT_FOUND:
                return Err(AppError.NOT_FOUND)
            case Err(err):
                return Err(err)

        result = await self._role_repo.revoke_role_from_user(
            input_dto.user_id,
            input_dto.role_id,
        )
        if result.is_err():
            return Err(result.error)

        return Ok(RevokeRoleOutput(was_revoked=True))
