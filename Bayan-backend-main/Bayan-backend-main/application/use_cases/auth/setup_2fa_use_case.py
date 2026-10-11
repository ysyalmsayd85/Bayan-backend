"""Use Case: Setup TOTP 2FA.

Phase 3.3 — POST /users/me/2fa/setup
"""

from __future__ import annotations

import asyncio
import logging
import secrets
from dataclasses import dataclass, field

from application.ports.external.password_hasher_port import PasswordHasherPort
from application.ports.external.totp_encryptor_port import TotpEncryptorPort
from application.ports.repositories.recovery_code_repo import RecoveryCodeRepo
from application.ports.repositories.totp_repo import TotpRepo
from application.ports.repositories.user_repo import UserRepo
from domain.entities.recovery_code import RecoveryCode
from domain.entities.user_totp import UserTotp
from shared.errors import AppError
from shared.ids import UserId, mk_recovery_code_id
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)

_NUM_RECOVERY_CODES = 10


@dataclass(frozen=True, slots=True, kw_only=True)
class Setup2faInput:
    user_id: UserId
    issuer_name: str = "Bayan"


@dataclass(frozen=True, slots=True, kw_only=True)
class Setup2faOutput:
    provisioning_uri: str
    recovery_codes: list[str] = field(default_factory=list)


class Setup2faUseCase:
    """Generate a TOTP secret and recovery codes.

    The secret is encrypted at rest. Recovery codes are shown ONCE.
    """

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
        input_dto: Setup2faInput,
    ) -> Result[Setup2faOutput, AppError]:
        import logging as _logging

        _logger = _logging.getLogger(__name__)
        try:
            import pyotp
        except ImportError:
            _logger.error("pyotp is not installed — 2FA setup unavailable.")
            return Err(AppError.UNAVAILABLE)

        user_result = await self._user_repo.get_by_id(input_dto.user_id)
        if user_result.is_err():
            return Err(user_result.unwrap_err())
        user = user_result.unwrap()

        existing = await self._totp_repo.get_by_user_id(input_dto.user_id)
        if existing.is_ok() and (totp := existing.unwrap()) is not None and totp.enabled:
            return Err(AppError.CONFLICT)

        try:
            secret = pyotp.random_base32()
            secret_encrypted = self._encryptor.encrypt(secret)
        except Exception as exc:
            _logger.error("Failed to generate TOTP secret: %s", exc, exc_info=True)
            return Err(AppError.INTERNAL)

        totp = UserTotp.new(user_id=input_dto.user_id, secret_encrypted=secret_encrypted)
        save_result = await self._totp_repo.save(totp)
        if save_result.is_err():
            return Err(save_result.unwrap_err())

        # Generate recovery codes
        plaintext_codes = []
        hash_entities = []
        TenantContext.get()
        for _ in range(_NUM_RECOVERY_CODES):
            code = secrets.token_urlsafe(16)
            plaintext_codes.append(code)
            code_hash = await asyncio.to_thread(self._hasher.hash, code)
            hash_entities.append(
                RecoveryCode(
                    id=mk_recovery_code_id(),
                    user_id=input_dto.user_id,
                    code_hash=code_hash,
                )
            )

        delete_result = await self._recovery_code_repo.delete_all_for_user(input_dto.user_id)
        if delete_result.is_err():
            logger.warning("Failed to delete old recovery codes: %s", delete_result.unwrap_err())

        create_result = await self._recovery_code_repo.create_many(hash_entities)
        if create_result.is_err():
            return Err(create_result.unwrap_err())

        # Build provisioning URI
        email = user.email or str(input_dto.user_id)
        try:
            totp_obj = pyotp.TOTP(secret)
            provisioning_uri = totp_obj.provisioning_uri(
                name=email,
                issuer_name=input_dto.issuer_name,
            )
        except Exception as exc:
            _logger.error("Failed to build provisioning URI: %s", exc, exc_info=True)
            return Err(AppError.INTERNAL)

        return Ok(
            Setup2faOutput(
                provisioning_uri=provisioning_uri,
                recovery_codes=plaintext_codes,
            )
        )
