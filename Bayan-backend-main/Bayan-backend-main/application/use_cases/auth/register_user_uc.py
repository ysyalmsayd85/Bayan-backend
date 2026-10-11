from __future__ import annotations

import asyncio
import logging
import secrets
from dataclasses import dataclass

from application.ports.external.email_port import EmailPort
from application.ports.external.password_hasher_port import PasswordHasherPort
from application.ports.external.token_store_port import TokenStorePort
from application.ports.repositories.tenant_repo import TenantRepo
from application.ports.repositories.user_repo import UserRepo
from domain.entities.tenant import Tenant
from domain.entities.user import User
from domain.value_objects.tenant_tier import TenantTier
from domain.value_objects.user_status import UserStatus
from shared.errors import AppError
from shared.ids import TenantId, UserId, mk_tenant_id, mk_user_id
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class RegisterUserInput:
    email: str
    password: str = ""
    display_name: str = ""
    tenant_name: str = ""
    language: str = "ar"


@dataclass(frozen=True, slots=True, kw_only=True)
class RegisterUserOutput:
    user_id: UserId
    tenant_id: TenantId
    message: str
    email_verified: bool


class RegisterUserUseCase:
    def __init__(
        self,
        user_repo: UserRepo,
        tenant_repo: TenantRepo,
        email_port: EmailPort,
        token_store: TokenStorePort,
        hasher: PasswordHasherPort,
        verification_ttl_minutes: int = 10,
        auto_verify: bool = False,
    ) -> None:
        self._user_repo = user_repo
        self._tenant_repo = tenant_repo
        self._email_port = email_port
        self._token_store = token_store
        self._hasher = hasher
        self._verification_ttl_minutes = verification_ttl_minutes
        self._auto_verify = auto_verify

    async def __call__(
        self,
        input_dto: RegisterUserInput,
    ) -> Result[RegisterUserOutput, AppError]:
        email = input_dto.email.strip().lower()
        if not email or "@" not in email:
            return Err(AppError.INVALID_INPUT)

        password = input_dto.password
        if not password or len(password) < 8:
            return Err(AppError.INVALID_INPUT)

        existing = await self._user_repo.get_by_email(email)
        if isinstance(existing, Ok):
            return Err(AppError.EMAIL_ALREADY_EXISTS)

        user_id = mk_user_id()
        tenant_id = mk_tenant_id()

        base_slug = _slugify(input_dto.tenant_name or input_dto.display_name or "tenant")
        tenant_slug = base_slug
        tenant = Tenant(
            id=tenant_id,
            name=input_dto.tenant_name or input_dto.display_name or "My Library",
            slug=tenant_slug,
            tier=TenantTier.FREE,
        )
        save_result = await self._tenant_repo.save(tenant)
        if isinstance(save_result, Err) and save_result.unwrap_err() is AppError.CONFLICT:
            for suffix in range(2, 100):
                tenant_slug = f"{base_slug}-{suffix}"
                retry_tenant = Tenant(
                    id=mk_tenant_id(),
                    name=input_dto.tenant_name or input_dto.display_name or "My Library",
                    slug=tenant_slug,
                    tier=TenantTier.FREE,
                )
                save_result = await self._tenant_repo.save(retry_tenant)
                if isinstance(save_result, Ok):
                    tenant_id = retry_tenant.id
                    tenant = retry_tenant
                    break
            else:
                return Err(AppError.CONFLICT)
        elif isinstance(save_result, Err):
            return save_result

        password_hash: str | None = None
        if password:
            password_hash = await asyncio.to_thread(self._hasher.hash, password)

        email_verified = self._auto_verify
        status = UserStatus.ACTIVE if self._auto_verify else UserStatus.UNVERIFIED

        user = User(
            tenant_id=tenant_id,
            id=user_id,
            display_name=input_dto.display_name or "",
            email=email,
            email_verified=email_verified,
            password_hash=password_hash,
            status=status,
            language=input_dto.language,
        )

        save_result = await self._user_repo.save(user)
        if isinstance(save_result, Err):
            return save_result

        if self._auto_verify:
            return Ok(
                RegisterUserOutput(
                    user_id=user_id,
                    tenant_id=tenant_id,
                    message="Registration successful — email auto-verified.",
                    email_verified=True,
                )
            )

        code = _generate_code()
        key = f"verify:{email}:{code}"

        await self._token_store.setex(
            key=key,
            value=str(user_id),
            ttl_seconds=self._verification_ttl_minutes * 60,
        )

        try:
            await self._email_port.send_verification_code(
                to_email=email,
                code=code,
                ttl_minutes=self._verification_ttl_minutes,
            )
        except Exception as exc:
            logger.warning("[RegisterUserUC] Email send failed: %s", exc)

        return Ok(
            RegisterUserOutput(
                user_id=user_id,
                tenant_id=tenant_id,
                message=f"Verification code sent to {email}",
                email_verified=False,
            )
        )


def _generate_code() -> str:
    return str(secrets.randbelow(900000) + 100000)


def _slugify(name: str) -> str:
    import re

    s = re.sub(r"[^a-zA-Z0-9\u0600-\u06FF\s-]", "", name).strip().lower()
    s = re.sub(r"[\s-]+", "-", s)
    s = s.strip("-")
    if not s:
        s = "tenant"
    return s[:63]
