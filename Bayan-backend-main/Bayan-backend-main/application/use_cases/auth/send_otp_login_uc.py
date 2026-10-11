"""Use Case: Send email OTP for 2FA login.

F6.1 — Email OTP as alternative to TOTP for login 2FA.
Generates a 6-digit code, stores in Redis with TTL, sends via email.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass

from application.ports.external.email_port import EmailPort
from application.ports.external.token_store_port import TokenStorePort
from shared.codes import hash_otp_code
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True, slots=True, kw_only=True)
class SendOtpLoginInput:
    user_id: UserId
    email: str


@dataclass(frozen=True, slots=True, kw_only=True)
class SendOtpLoginOutput:
    message: str
    expires_in: int


class SendOtpLoginUseCase:
    """Generate and send a 6-digit OTP code for email-based 2FA login."""

    def __init__(
        self,
        email_port: EmailPort,
        token_store: TokenStorePort,
        otp_ttl_seconds: int = 300,
    ) -> None:
        self._email_port = email_port
        self._token_store = token_store
        self._otp_ttl_seconds = otp_ttl_seconds

    async def __call__(
        self,
        input_dto: SendOtpLoginInput,
    ) -> Result[SendOtpLoginOutput, AppError]:
        code = str(secrets.randbelow(900000) + 100000)
        # F-001 (5.6.4): never store the raw code — use its digest as the key.
        key = f"otp:login:{input_dto.user_id}:{hash_otp_code(code)}"

        await self._token_store.setex(
            key=key,
            value=str(input_dto.user_id),
            ttl_seconds=self._otp_ttl_seconds,
        )

        try:
            await self._email_port.send_verification_code(
                to_email=input_dto.email,
                code=code,
                ttl_minutes=self._otp_ttl_seconds // 60,
            )
        except Exception:
            return Err(AppError.UNAVAILABLE)

        return Ok(
            SendOtpLoginOutput(
                message=f"OTP code sent to {input_dto.email}",
                expires_in=self._otp_ttl_seconds,
            )
        )
