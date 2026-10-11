"""Use Case: Request soft-deletion of a user account.

BAYAN AUTH MIGRATION — Phase 7, Batch 7.D
──────────────────────────────────────────
Marks the user account as ``PENDING_DELETION`` and sets the
``deleted_at`` timestamp, starting the 30-day grace period.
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
class RequestAccountDeletionInput:
    """Parameters for requesting account deletion.

    user_id:
        The user requesting deletion.
    """

    user_id: UserId


@dataclass(frozen=True, slots=True, kw_only=True)
class RequestAccountDeletionOutput:
    """Successful deletion request.

    message:
        Confirmation with grace-period info.
    """

    message: str


class RequestAccountDeletionUseCase:
    """Set an account to pending-deletion status.

    Flow
    ----
    1. Load the user by ID.
    2. If already ``PENDING_DELETION``, return ok (idempotent).
    3. Call ``user.request_deletion()`` to get a new User instance.
    4. Persist via ``UserRepo.save``.
    """

    def __init__(self, user_repo: UserRepo) -> None:
        self._user_repo = user_repo

    async def __call__(
        self,
        input_dto: RequestAccountDeletionInput,
    ) -> Result[RequestAccountDeletionOutput, AppError]:
        result = await self._user_repo.get_by_id(input_dto.user_id)
        if result.is_err():
            return Err(result.unwrap_err())
        user = result.unwrap()

        if user.is_pending_deletion:
            return Ok(
                RequestAccountDeletionOutput(
                    message="Account deletion is already in progress.",
                )
            )
        if user.is_banned:
            return Err(AppError.FORBIDDEN)

        updated = user.request_deletion()
        save_result = await self._user_repo.save(updated)
        if save_result.is_err():
            return Err(save_result.error)

        return Ok(
            RequestAccountDeletionOutput(
                message="Account deletion requested. Your account will be permanently deleted after 30 days.",
            )
        )
