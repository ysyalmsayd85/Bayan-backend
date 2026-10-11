"""Use Case: Confirm email change with verification code.

Phase 3.2 — POST /users/me/email/confirm
"""

from __future__ import annotations

import hmac
import logging
from dataclasses import dataclass

from application.ports.repositories.user_repo import UserRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result
from shared.time_utils import utc_now

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfirmEmailChangeInput:
    user_id: UserId
    code: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfirmEmailChangeOutput:
    message: str
    email: str


class ConfirmEmailChangeUseCase:
    """Confirm an email change by verifying the code sent to the new address.

    On success, switches the email, re-evaluates SUPER_ADMIN status.
    """

    def __init__(self, user_repo: UserRepo) -> None:
        self._user_repo = user_repo

    async def __call__(
        self,
        input_dto: ConfirmEmailChangeInput,
    ) -> Result[ConfirmEmailChangeOutput, AppError]:
        user_result = await self._user_repo.get_by_id(input_dto.user_id)
        if user_result.is_err():
            return Err(user_result.unwrap_err())
        user = user_result.unwrap()

        if not user.pending_email or not user.pending_email_code:
            return Err(AppError.INVALID_INPUT)

        if not hmac.compare_digest(user.pending_email_code, input_dto.code):
            return Err(AppError.VERIFICATION_CODE_INVALID)

        if user.pending_email_code_expires_at and user.pending_email_code_expires_at < utc_now():
            return Err(AppError.TOKEN_EXPIRED)

        new_email = user.pending_email
        confirmed = user.confirm_email_change(new_email)
        save_result = await self._user_repo.save(confirmed)
        if save_result.is_err():
            return Err(save_result.unwrap_err())

        return Ok(
            ConfirmEmailChangeOutput(
                message="Email changed successfully",
                email=new_email,
            )
        )
