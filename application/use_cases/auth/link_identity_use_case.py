"""Use Case: Link a provider identity to a central User.

BAYAN AUTH MIGRATION — Phase 4
───────────────────────────────
Links an external provider identity (TelegramId, GoogleSub) to an
existing central UserId.  Each provider identity can be linked to at
most one UserId.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.repositories.identity_repo import IdentityRepo
from domain.entities.user_identity import UserIdentity
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import UserId, mk_identity_id
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class LinkIdentityInput:
    """Parameters for linking a provider identity.

    user_id:
        The central UserId to link the identity to.
    provider:
        Provider name e.g. ``"telegram"``, ``"google"``.
    provider_identity:
        The unique ID on the provider side.
    force:
        If ``True``, unlink any existing identity for this
        provider pair before linking.  Default ``False``.
    """

    user_id: UserId
    provider: str
    provider_identity: str
    force: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class LinkIdentityOutput:
    """Successful link result.

    identity:
        The newly created UserIdentity entity.
    was_replaced:
        True when an existing identity was unlinked to make room
        (only possible when ``force=True``).
    """

    identity: UserIdentity
    was_replaced: bool


class LinkIdentityUseCase:
    """Link a provider identity to a central User.

    Flow:
      1. Check that the provider identity is not already linked.
      2. Optionally force-unlink an existing binding.
      3. Create and persist the new UserIdentity.
    """

    def __init__(self, identity_repo: IdentityRepo) -> None:
        self._identity_repo = identity_repo

    async def __call__(
        self,
        input_dto: LinkIdentityInput,
    ) -> Result[LinkIdentityOutput, AppError]:
        provider = input_dto.provider
        provider_id = input_dto.provider_identity

        # 1. Check existing binding
        existing = await self._identity_repo.get_by_provider(
            provider,
            provider_id,
        )

        was_replaced = False
        match existing:
            case Ok(identity):
                if identity.user_id == input_dto.user_id:
                    # Already linked to this user — idempotent success.
                    return Ok(
                        LinkIdentityOutput(
                            identity=identity,
                            was_replaced=False,
                        )
                    )
                if not input_dto.force:
                    return Err(AppError.IDENTITY_CONFLICT)
                # Force: unlink the existing binding.
                delete_result = await self._identity_repo.delete(identity.id)
                if delete_result.is_err():
                    return Err(delete_result.error)
                was_replaced = True
            case Err(err) if err is AppError.NOT_FOUND:
                pass  # No existing binding — proceed.
            case Err(err):
                return Err(err)

        # 2. Create and persist the new identity
        tenant_id = TenantContext.get() or DEFAULT_TENANT_ID
        identity = UserIdentity(
            id=mk_identity_id(),
            user_id=input_dto.user_id,
            provider=provider,
            provider_identity=provider_id,
            tenant_id=tenant_id,
        )

        save_result = await self._identity_repo.save(identity)
        if save_result.is_err():
            return Err(save_result.error)

        return Ok(
            LinkIdentityOutput(
                identity=identity,
                was_replaced=was_replaced,
            )
        )
