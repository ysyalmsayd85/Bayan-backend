"""Use Case: Request an email change.

Phase 3.2 — POST /users/me/email/change
"""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass
from datetime import timedelta

from application.ports.external.email_port import EmailPort
from application.ports.repositories.user_repo import UserRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result
from shared.time_utils import utc_now

logger = logging.getLogger(__name__)

_DEFAULT_CODE_TTL_MINUTES = 15


@dataclass(frozen=True, slots=True, kw_only=True)
class ChangeEmailInput:
    user_id: UserId
    new_email: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ChangeEmailOutput:
    message: str


class ChangeEmailUseCase:
    """Store a pending email and send a verification code to the NEW address.

    Does NOT switch the email yet — that happens on confirm.
    """

    def __init__(
        self,
        user_repo: UserRepo,
        email_port: EmailPort,
        code_ttl_minutes: int = _DEFAULT_CODE_TTL_MINUTES,
    ) -> None:
        self._user_repo = user_repo
        self._email_port = email_port
        self._ttl = code_ttl_minutes

    async def __call__(
        self,
        input_dto: ChangeEmailInput,
    ) -> Result[ChangeEmailOutput, AppError]:
        new_email = input_dto.new_email.strip().lower()

        existing = await self._user_repo.get_by_email(new_email)
        if existing.is_ok():
            return Err(AppError.EMAIL_ALREADY_EXISTS)

        user_result = await self._user_repo.get_by_id(input_dto.user_id)
        if user_result.is_err():
            return Err(user_result.unwrap_err())
        user = user_result.unwrap()

        if user.email and user.email.lower() == new_email:
            return Err(AppError.CONFLICT)

        code = str(secrets.randbelow(900000) + 100000)
        expires_at = utc_now() + timedelta(minutes=self._ttl)

        updated = user.with_pending_email(new_email, code, expires_at)
        save_result = await self._user_repo.save(updated)
        if save_result.is_err():
            return Err(save_result.unwrap_err())

        try:
            await self._email_port.send_verification_code(
                to_email=new_email,
                code=code,
                ttl_minutes=self._ttl,
            )
        except Exception as exc:
            logger.warning("Failed to send email change verification: %s", exc)

        return Ok(ChangeEmailOutput(message="Verification code sent to new email"))
