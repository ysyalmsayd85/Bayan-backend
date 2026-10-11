"""Use Case: Resolve a provider identity to a central UserId.

BAYAN AUTH MIGRATION — Phase 6, Batch 6.A
──────────────────────────────────────────
The Golden Rule in action: given (provider, provider_user_id), find or
create a central UserAccount and return UserId.  Use cases upstream of
this point never see provider-specific IDs.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.repositories.identity_repo import IdentityRepo
from application.ports.repositories.user_repo import UserRepo
from domain.entities.user import User
from domain.entities.user_identity import UserIdentity
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import UserId, mk_identity_id, mk_user_id
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class ResolveIdentityInput:
    """Parameters for resolving a provider identity.

    provider:
        Provider name e.g. ``"telegram"``, ``"google"``.
    provider_identity:
        The unique ID on the provider side.
    display_name:
        Optional display name used when creating a new account.
    language:
        Optional language tag for new accounts (default ``"ar"``).
    email:
        Verified email from the provider.  When set, the created user
        will have the email stored and marked as verified.
    email_verified:
        Whether the provider attests the email is verified.
    """

    provider: str
    provider_identity: str
    display_name: str = ""
    language: str = "ar"
    email: str | None = None
    email_verified: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class ResolveIdentityOutput:
    """Successful identity resolution.

    user_id:
        The central UserId resolved or created.
    is_new_user:
        True when a new central account was created on the fly.
    """

    user_id: UserId
    is_new_user: bool


class ResolveIdentityUseCase:
    """Resolve a provider identity to a central UserId.

    Flow
    ----
    1. Look up the provider identity in ``IdentityRepo``.
    2. If found → return the existing ``user_id``.
    3. If not found → create a new ``User`` + ``UserIdentity``
       atomically, return ``(user_id, is_new_user=True)``.
    """

    def __init__(
        self,
        user_repo: UserRepo,
        identity_repo: IdentityRepo,
    ) -> None:
        self._user_repo = user_repo
        self._identity_repo = identity_repo

    async def __call__(
        self,
        input_dto: ResolveIdentityInput,
    ) -> Result[ResolveIdentityOutput, AppError]:
        provider = input_dto.provider
        provider_id = input_dto.provider_identity

        identity_result = await self._identity_repo.get_by_provider(
            provider,
            provider_id,
        )

        match identity_result:
            case Ok(identity):
                return Ok(
                    ResolveIdentityOutput(
                        user_id=identity.user_id,
                        is_new_user=False,
                    )
                )
            case Err(err) if err is AppError.NOT_FOUND:
                pass
            case Err(err):
                return Err(err)

        user_id = mk_user_id()
        identity_id = mk_identity_id()
        tenant_id = TenantContext.get() or DEFAULT_TENANT_ID

        user = User.new(
            user_id,
            tenant_id=tenant_id,
            display_name=input_dto.display_name,
            language=input_dto.language,
            email=input_dto.email,
            email_verified=input_dto.email_verified,
        )
        identity = UserIdentity(
            id=identity_id,
            user_id=user_id,
            provider=provider,
            provider_identity=provider_id,
            tenant_id=tenant_id,
        )

        save_result = await self._user_repo.save(user)
        if save_result.is_err():
            return Err(save_result.error)

        identity_save = await self._identity_repo.save(identity)
        if identity_save.is_err():
            return Err(identity_save.error)

        return Ok(
            ResolveIdentityOutput(
                user_id=user_id,
                is_new_user=True,
            )
        )
