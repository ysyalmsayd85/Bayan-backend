"""Use Case: Restore a soft-deleted account.

BAYAN AUTH MIGRATION — Phase 7, Batch 7.D
──────────────────────────────────────────
Restores a user account from ``PENDING_DELETION`` back to ``ACTIVE``
status within the 30-day grace period.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.repositories.user_repo import UserRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class RestoreAccountInput:
    """Parameters for restoring an account.

    user_id:
        The user to restore.
    """

    user_id: UserId


@dataclass(frozen=True, slots=True, kw_only=True)
class RestoreAccountOutput:
    """Successful restoration.

    message:
        Confirmation message.
    """

    message: str


class RestoreAccountUseCase:
    """Restore a user account from pending deletion.

    Flow
    ----
    1. Load the user by ID.
    2. If not ``PENDING_DELETION``, return Err (nothing to restore).
    3. Call ``user.restore()`` to get a new User instance.
    4. Persist via ``UserRepo.save``.
    """

    def __init__(self, user_repo: UserRepo) -> None:
        self._user_repo = user_repo

    async def __call__(
        self,
        input_dto: RestoreAccountInput,
    ) -> Result[RestoreAccountOutput, AppError]:
        result = await self._user_repo.get_by_id(input_dto.user_id)
        if result.is_err():
            return Err(result.unwrap_err())
        user = result.unwrap()

        if not user.is_pending_deletion:
            return Err(AppError.INVALID_INPUT)

        updated = user.restore()
        save_result = await self._user_repo.save(updated)
        if save_result.is_err():
            return Err(save_result.error)

        return Ok(
            RestoreAccountOutput(
                message="Account restored successfully.",
            )
        )
