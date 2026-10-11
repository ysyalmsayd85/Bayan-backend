from __future__ import annotations

import secrets
from dataclasses import dataclass

from application.ports.external.email_port import EmailPort
from application.ports.external.token_store_port import TokenStorePort
from application.ports.repositories.user_repo import UserRepo
from shared.errors import AppError
from shared.result import Err, Ok, Result


@dataclass(frozen=True, slots=True, kw_only=True)
class SendVerificationEmailInput:
    email: str
    language: str = "ar"


@dataclass(frozen=True, slots=True, kw_only=True)
class SendVerificationEmailOutput:
    message: str


class SendVerificationEmailUseCase:
    def __init__(
        self,
        user_repo: UserRepo,
        email_port: EmailPort,
        token_store: TokenStorePort,
        verification_ttl_minutes: int = 10,
    ) -> None:
        self._user_repo = user_repo
        self._email_port = email_port
        self._token_store = token_store
        self._verification_ttl_minutes = verification_ttl_minutes

    async def __call__(
        self,
        input_dto: SendVerificationEmailInput,
    ) -> Result[SendVerificationEmailOutput, AppError]:
        user_result = await self._user_repo.get_by_email(input_dto.email)
        if isinstance(user_result, Err):
            # H-005: Always return success to prevent user enumeration
            return Ok(
                SendVerificationEmailOutput(
                    message="If the email exists, a verification code has been sent.",
                )
            )

        user = user_result.unwrap()
        if user.email_verified:
            return Err(AppError.EMAIL_ALREADY_VERIFIED)

        code = str(secrets.randbelow(900000) + 100000)
        key = f"verify:{user.email}:{code}"

        await self._token_store.setex(
            key=key,
            value=str(user.id),
            ttl_seconds=self._verification_ttl_minutes * 60,
        )

        try:
            await self._email_port.send_verification_code(
                to_email=user.email or "",
                code=code,
                ttl_minutes=self._verification_ttl_minutes,
            )
        except Exception:
            return Err(AppError.UNAVAILABLE)

        return Ok(
            SendVerificationEmailOutput(
                message=f"Verification code sent to {user.email}",
            )
        )
