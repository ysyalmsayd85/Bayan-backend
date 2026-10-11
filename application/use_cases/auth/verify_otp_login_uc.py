"""Use Case: Verify email OTP during login (alternative to TOTP).

F6.1 — Verifies the 6-digit OTP code sent via email and issues a session.
"""

from __future__ import annotations

from dataclasses import dataclass

from application.ports.external.token_store_port import TokenStorePort
from application.use_cases.auth.issue_session_use_case import (
    IssueSessionInput,
    IssueSessionUseCase,
)
from shared.codes import hash_otp_code
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True, slots=True, kw_only=True)
class VerifyOtpLoginInput:
    user_id: UserId
    code: str


@dataclass(frozen=True, slots=True, kw_only=True)
class VerifyOtpLoginOutput:
    user_id: UserId
    access_token: str
    refresh_token: str
    expires_in: int
    tenant_id: str


class VerifyOtpLoginUseCase:
    """Verify an email OTP code during login and issue a session."""

    def __init__(
        self,
        token_store: TokenStorePort,
        issue_session_use_case: IssueSessionUseCase,
    ) -> None:
        self._token_store = token_store
        self._issue_session = issue_session_use_case

    async def __call__(
        self,
        input_dto: VerifyOtpLoginInput,
    ) -> Result[VerifyOtpLoginOutput, AppError]:
        # F-001 (5.6.4): the key is keyed on the code digest, matching send_otp_login_uc.
        key = f"otp:login:{input_dto.user_id}:{hash_otp_code(input_dto.code)}"
        stored_user_id = await self._token_store.consume(key)

        if stored_user_id is None:
            return Err(AppError.VERIFICATION_CODE_INVALID)

        if stored_user_id != str(input_dto.user_id):
            return Err(AppError.VERIFICATION_CODE_INVALID)

        session_result = await self._issue_session(IssueSessionInput(user_id=input_dto.user_id))
        if session_result.is_err():
            return Err(session_result.unwrap_err())

        session_output = session_result.unwrap()
        return Ok(
            VerifyOtpLoginOutput(
                user_id=input_dto.user_id,
                access_token=session_output.access_token,
                refresh_token=session_output.refresh_token,
                expires_in=session_output.expires_in,
                tenant_id=str(session_output.session.tenant_id),
            )
        )
