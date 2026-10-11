"""Use Case: List all RBAC roles in the system.

BAYAN AUTH MIGRATION — Phase 8, Batch 8.B
──────────────────────────────────────────
Returns the full list of roles for admin management UIs.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.repositories.role_repo import RoleRepo
from domain.entities.role import Role
from shared.errors import AppError
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class ListRolesInput:
    """Parameters for listing roles (none currently)."""


@dataclass(frozen=True, slots=True, kw_only=True)
class ListRolesOutput:
    """All roles in the system.

    roles:
        The full list of role entities.
    """

    roles: list[Role]


class ListRolesUseCase:
    """List every RBAC role in the system.

    Flow
    ----
    1. Call ``RoleRepo.get_all()``.
    2. Return the list.
    """

    def __init__(self, role_repo: RoleRepo) -> None:
        self._role_repo = role_repo

    async def __call__(
        self,
        input_dto: ListRolesInput,
    ) -> Result[ListRolesOutput, AppError]:
        result = await self._role_repo.get_all()
        match result:
            case Ok(roles):
                return Ok(ListRolesOutput(roles=roles))
            case Err(err):
                return Err(err)
        return Err(AppError.INTERNAL)
