"""Use Case: Disable TOTP 2FA.

Phase 3.3 — DELETE /users/me/2fa
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from application.ports.external.password_hasher_port import PasswordHasherPort
from application.ports.external.totp_encryptor_port import TotpEncryptorPort
from application.ports.repositories.recovery_code_repo import RecoveryCodeRepo
from application.ports.repositories.totp_repo import TotpRepo
from application.ports.repositories.user_repo import UserRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class Disable2faInput:
    user_id: UserId
    code: str
    password: str  # H-008: Require password re-verification


@dataclass(frozen=True, slots=True, kw_only=True)
class Disable2faOutput:
    message: str


class Disable2faUseCase:
    """Disable 2FA after verifying a current TOTP code and password."""

    def __init__(
        self,
        totp_repo: TotpRepo,
        recovery_code_repo: RecoveryCodeRepo,
        user_repo: UserRepo,
        hasher: PasswordHasherPort,
        encryptor: TotpEncryptorPort,
    ) -> None:
        self._totp_repo = totp_repo
        self._recovery_code_repo = recovery_code_repo
        self._user_repo = user_repo
        self._hasher = hasher
        self._encryptor = encryptor

    async def __call__(
        self,
        input_dto: Disable2faInput,
    ) -> Result[Disable2faOutput, AppError]:
        import pyotp

        # H-008: Verify password before allowing 2FA disable
        user_result = await self._user_repo.get_by_id(input_dto.user_id)
        if user_result.is_err():
            return Err(user_result.unwrap_err())
        user = user_result.unwrap()

        if not user.password_hash:
            return Err(AppError.FORBIDDEN)

        if not await asyncio.to_thread(self._hasher.verify, user.password_hash, input_dto.password):
            return Err(AppError.FORBIDDEN)

        totp_result = await self._totp_repo.get_by_user_id(input_dto.user_id)
        if totp_result.is_err():
            return Err(totp_result.unwrap_err())
        totp = totp_result.unwrap()

        if totp is None or not totp.enabled:
            return Err(AppError.NOT_FOUND)

        secret = self._encryptor.decrypt(totp.secret_encrypted)
        totp_obj = pyotp.TOTP(secret)
        if not totp_obj.verify(input_dto.code, valid_window=1):
            # Also check recovery codes
            unused_result = await self._recovery_code_repo.get_unused_by_user_id(input_dto.user_id)
            if unused_result.is_ok():
                for rc in unused_result.unwrap():
                    if await asyncio.to_thread(self._hasher.verify, rc.code_hash, input_dto.code):
                        await self._recovery_code_repo.find_and_mark_used(
                            input_dto.user_id,
                            rc.code_hash,
                        )
                        break
                else:
                    return Err(AppError.VERIFICATION_CODE_INVALID)
            else:
                return Err(AppError.VERIFICATION_CODE_INVALID)

        delete_totp = await self._totp_repo.delete(input_dto.user_id)
        if delete_totp.is_err():
            return Err(delete_totp.unwrap_err())

        delete_codes = await self._recovery_code_repo.delete_all_for_user(input_dto.user_id)
        if delete_codes.is_err():
            logger.warning("Failed to delete recovery codes: %s", delete_codes.unwrap_err())

        return Ok(Disable2faOutput(message="2FA disabled successfully"))
