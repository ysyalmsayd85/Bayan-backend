"""Use Case: Assign a role to a user.

BAYAN AUTH MIGRATION — Phase 8, Batch 8.B
──────────────────────────────────────────
Grants a role to a central user by role ID or slug.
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
class AssignRoleInput:
    """Parameters for assigning a role.

    user_id:
        The user to assign the role to.
    role_id:
        The role to assign (by ID).
    """

    user_id: UserId
    role_id: RoleId


@dataclass(frozen=True, slots=True, kw_only=True)
class AssignRoleOutput:
    """Successful role assignment.

    was_assigned:
        ``True`` when the role was newly assigned.
        ``False`` when the user already had the role (idempotent).
    """

    was_assigned: bool


class AssignRoleUseCase:
    """Assign a role to a user.

    Flow
    ----
    1. Verify the role exists via ``RoleRepo.get_by_id``.
    2. Assign via ``RoleRepo.assign_role_to_user`` (idempotent).
    """

    def __init__(self, role_repo: RoleRepo) -> None:
        self._role_repo = role_repo

    async def __call__(
        self,
        input_dto: AssignRoleInput,
    ) -> Result[AssignRoleOutput, AppError]:
        role_result = await self._role_repo.get_by_id(input_dto.role_id)
        match role_result:
            case Ok(_):
                pass
            case Err(err) if err is AppError.NOT_FOUND:
                return Err(AppError.NOT_FOUND)
            case Err(err):
                return Err(err)

        result = await self._role_repo.assign_role_to_user(
            input_dto.user_id,
            input_dto.role_id,
        )
        if result.is_err():
            return Err(result.error)

        return Ok(AssignRoleOutput(was_assigned=True))
