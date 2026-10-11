"""Use Case: Verify TOTP 2FA to enable it.

Phase 3.3 — POST /users/me/2fa/verify
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.external.totp_encryptor_port import TotpEncryptorPort
from application.ports.repositories.totp_repo import TotpRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class Verify2faInput:
    user_id: UserId
    code: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Verify2faOutput:
    message: str


class Verify2faUseCase:
    """Confirm a valid TOTP code to enable2FA."""

    def __init__(self, totp_repo: TotpRepo, encryptor: TotpEncryptorPort) -> None:
        self._totp_repo = totp_repo
        self._encryptor = encryptor

    async def __call__(
        self,
        input_dto: Verify2faInput,
    ) -> Result[Verify2faOutput, AppError]:
        import pyotp

        totp_result = await self._totp_repo.get_by_user_id(input_dto.user_id)
        if totp_result.is_err():
            return Err(totp_result.unwrap_err())
        totp = totp_result.unwrap()

        if totp is None:
            return Err(AppError.NOT_FOUND)

        if totp.enabled:
            return Err(AppError.CONFLICT)

        secret = self._encryptor.decrypt(totp.secret_encrypted)
        totp_obj = pyotp.TOTP(secret)
        if not totp_obj.verify(input_dto.code, valid_window=1):
            return Err(AppError.VERIFICATION_CODE_INVALID)

        confirmed = totp.confirm()
        save_result = await self._totp_repo.save(confirmed)
        if save_result.is_err():
            return Err(save_result.unwrap_err())

        return Ok(Verify2faOutput(message="2FA enabled successfully"))
