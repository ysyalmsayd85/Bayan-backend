from __future__ import annotations

import asyncio
import logging
import secrets
from dataclasses import dataclass

from application.ports.external.email_port import EmailPort
from application.ports.external.password_hasher_port import PasswordHasherPort
from application.ports.external.token_store_port import TokenStorePort
from application.ports.repositories.user_repo import UserRepo
from domain.entities.user import User
from domain.value_objects.user_status import UserStatus
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result
from shared.time_utils import utc_now

logger = logging.getLogger(__name__)

_DEFAULT_VERIFICATION_TTL_MINUTES = 10


@dataclass(frozen=True, slots=True, kw_only=True)
class LinkEmailInput:
    user_id: UserId
    email: str
    password: str


@dataclass(frozen=True, slots=True, kw_only=True)
class LinkEmailOutput:
    user_id: UserId
    message: str


class LinkEmailUseCase:
    def __init__(
        self,
        user_repo: UserRepo,
        hasher: PasswordHasherPort,
        email_port: EmailPort | None = None,
        token_store: TokenStorePort | None = None,
        verification_ttl_minutes: int = _DEFAULT_VERIFICATION_TTL_MINUTES,
    ) -> None:
        self._user_repo = user_repo
        self._email_port = email_port
        self._token_store = token_store
        self._hasher = hasher
        self._verification_ttl_minutes = verification_ttl_minutes

    async def __call__(
        self,
        input_dto: LinkEmailInput,
    ) -> Result[LinkEmailOutput, AppError]:
        email = input_dto.email.strip().lower()
        if not email or "@" not in email:
            return Err(AppError.INVALID_INPUT)

        password = input_dto.password
        if password and len(password) < 8:
            return Err(AppError.INVALID_INPUT)

        user_result = await self._user_repo.get_by_id(input_dto.user_id)
        if user_result.is_err():
            return Err(AppError.NOT_FOUND)

        user = user_result.unwrap()

        if user.email is not None:
            return Err(AppError.CONFLICT)

        existing = await self._user_repo.get_by_email(email)
        if isinstance(existing, Ok):
            return Err(AppError.EMAIL_ALREADY_EXISTS)

        password_hash = await asyncio.to_thread(self._hasher.hash, password)
        # H-006: Do NOT auto-verify — require email verification
        updated = User(
            tenant_id=user.tenant_id,
            id=user.id,
            display_name=user.display_name,
            avatar_url=user.avatar_url,
            email=email,
            email_verified=False,
            password_hash=password_hash,
            status=UserStatus.ACTIVE,
            language=user.language,
            created_at=user.created_at,
            updated_at=utc_now(),
            deleted_at=user.deleted_at,
            profile=user.profile,
        )

        save_result = await self._user_repo.save(updated)
        if save_result.is_err():
            return Err(save_result.error)

        # H-006: Send verification code after linking email
        if self._email_port and self._token_store:
            code = str(secrets.randbelow(900000) + 100000)
            key = f"verify:{email}:{code}"
            await self._token_store.setex(
                key=key,
                value=str(user.id),
                ttl_seconds=self._verification_ttl_minutes * 60,
            )
            try:
                await self._email_port.send_verification_code(
                    to_email=email,
                    code=code,
                    ttl_minutes=self._verification_ttl_minutes,
                )
            except Exception as exc:
                logger.warning("[LinkEmailUC] Failed to send verification email: %s", exc)

        return Ok(
            LinkEmailOutput(
                user_id=user.id,
                message="Email linked successfully. Please verify your email.",
            )
        )
