"""Use Case: Request a password reset (forgot password).

Phase 3.1 — POST /auth/forgot-password
"""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass

from application.ports.external.email_port import EmailPort
from application.ports.external.token_store_port import TokenStorePort
from application.ports.repositories.user_repo import UserRepo
from shared.errors import AppError
from shared.result import Ok, Result

logger = logging.getLogger(__name__)

_DEFAULT_RESET_TTL_MINUTES = 30


@dataclass(frozen=True, slots=True, kw_only=True)
class ForgotPasswordInput:
    email: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ForgotPasswordOutput:
    message: str


class ForgotPasswordUseCase:
    """Send a password reset email if the account exists.

    Always returns success (no user enumeration).
    """

    def __init__(
        self,
        user_repo: UserRepo,
        token_store: TokenStorePort,
        email_port: EmailPort,
        reset_ttl_minutes: int = _DEFAULT_RESET_TTL_MINUTES,
    ) -> None:
        self._user_repo = user_repo
        self._token_store = token_store
        self._email_port = email_port
        self._ttl = reset_ttl_minutes

    async def __call__(
        self,
        input_dto: ForgotPasswordInput,
    ) -> Result[ForgotPasswordOutput, AppError]:
        email = input_dto.email.strip().lower()
        user_result = await self._user_repo.get_by_email(email)

        if user_result.is_ok():
            user = user_result.unwrap()
            token = secrets.token_urlsafe(32)
            key = f"reset:{token}"
            await self._token_store.setex(key=key, value=str(user.id), ttl_seconds=self._ttl * 60)
            try:
                await self._email_port.send_verification_code(
                    to_email=email,
                    code=token,
                    ttl_minutes=self._ttl,
                )
            except Exception as exc:
                logger.warning("Failed to send reset email: %s", exc)

        return Ok(ForgotPasswordOutput(message="If the email exists, a reset link has been sent."))
