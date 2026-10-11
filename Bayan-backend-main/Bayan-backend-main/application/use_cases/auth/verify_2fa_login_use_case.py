"""Use Case: Verify 2FA during login (TOTP or recovery code).

Phase 3.3 — POST /auth/2fa
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from application.ports.external.password_hasher_port import PasswordHasherPort
from application.ports.external.totp_encryptor_port import TotpEncryptorPort
from application.ports.repositories.recovery_code_repo import RecoveryCodeRepo
from application.ports.repositories.totp_repo import TotpRepo
from application.use_cases.auth.issue_session_use_case import (
    IssueSessionInput,
    IssueSessionUseCase,
)
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class Verify2faLoginInput:
    user_id: UserId
    code: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Verify2faLoginOutput:
    user_id: UserId
    access_token: str
    refresh_token: str
    expires_in: int
    tenant_id: str


class Verify2faLoginUseCase:
    """Verify a TOTP code or recovery code during login and issue a session."""

    def __init__(
        self,
        totp_repo: TotpRepo,
        recovery_code_repo: RecoveryCodeRepo,
        issue_session_use_case: IssueSessionUseCase,
        hasher: PasswordHasherPort,
        encryptor: TotpEncryptorPort,
    ) -> None:
        self._totp_repo = totp_repo
        self._recovery_code_repo = recovery_code_repo
        self._issue_session = issue_session_use_case
        self._hasher = hasher
        self._encryptor = encryptor

    async def __call__(
        self,
        input_dto: Verify2faLoginInput,
    ) -> Result[Verify2faLoginOutput, AppError]:
        import pyotp

        totp_result = await self._totp_repo.get_by_user_id(input_dto.user_id)
        if totp_result.is_err():
            return Err(totp_result.unwrap_err())
        totp = totp_result.unwrap()

        if totp is None or not totp.enabled:
            return Err(AppError.NOT_FOUND)

        # Try TOTP first
        secret = self._encryptor.decrypt(totp.secret_encrypted)
        totp_obj = pyotp.TOTP(secret)
        if totp_obj.verify(input_dto.code, valid_window=1):
            session_result = await self._issue_session(
                IssueSessionInput(
                    user_id=input_dto.user_id,
                )
            )
            if session_result.is_err():
                return Err(session_result.unwrap_err())
            session_output = session_result.unwrap()
            return Ok(
                Verify2faLoginOutput(
                    user_id=input_dto.user_id,
                    access_token=session_output.access_token,
                    refresh_token=session_output.refresh_token,
                    expires_in=session_output.expires_in,
                    tenant_id=str(session_output.session.tenant_id),
                )
            )

        # Try recovery code
        unused_result = await self._recovery_code_repo.get_unused_by_user_id(input_dto.user_id)
        if unused_result.is_ok():
            for rc in unused_result.unwrap():
                if await asyncio.to_thread(self._hasher.verify, rc.code_hash, input_dto.code):
                    await self._recovery_code_repo.find_and_mark_used(
                        input_dto.user_id,
                        rc.code_hash,
                    )
                    session_result = await self._issue_session(
                        IssueSessionInput(
                            user_id=input_dto.user_id,
                        )
                    )
                    if session_result.is_err():
                        return Err(session_result.unwrap_err())
                    session_output = session_result.unwrap()
                    return Ok(
                        Verify2faLoginOutput(
                            user_id=input_dto.user_id,
                            access_token=session_output.access_token,
                            refresh_token=session_output.refresh_token,
                            expires_in=session_output.expires_in,
                            tenant_id=str(session_output.session.tenant_id),
                        )
                    )

        return Err(AppError.VERIFICATION_CODE_INVALID)
