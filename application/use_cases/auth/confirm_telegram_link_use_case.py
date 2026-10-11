"""Use Case: Confirm a Telegram deep-link token and link the account.

BAYAN AUTH MIGRATION — Phase 7, Batch 7.A
──────────────────────────────────────────
Validates the temporary token from the Telegram deep link and
permanently links the Telegram identity to the central Bayan account.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from application.ports.external.token_store_port import TokenStorePort
from application.ports.repositories.identity_repo import IdentityRepo
from domain.entities.user_identity import UserIdentity
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import UserId, mk_identity_id
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfirmTelegramLinkInput:
    """Parameters for confirming a Telegram link.

    token:
        The raw token received via the Telegram ``/start`` command.
    telegram_id:
        The Telegram user ID (integer) to link.
    """

    token: str
    telegram_id: int


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfirmTelegramLinkOutput:
    """Successful link confirmation.

    user_id:
        The central UserId that was linked.
    identity:
        The newly created UserIdentity entity.
    """

    user_id: UserId
    identity: UserIdentity


class ConfirmTelegramLinkUseCase:
    """Validate a deep-link token and link the Telegram identity.

    Flow
    ----
    1. Look up ``link:<token>`` in Redis.
    2. If missing or expired → return ``Err(TOKEN_INVALID)``.
    3. Parse the ``user_id`` from the stored payload.
    4. Check that the Telegram identity is not already linked.
    5. Create a ``UserIdentity`` linking ``telegram_id`` to ``user_id``.
    6. Delete the consumed token from Redis.
    """

    def __init__(
        self,
        token_store: TokenStorePort,
        identity_repo: IdentityRepo,
    ) -> None:
        self._token_store = token_store
        self._identity_repo = identity_repo

    async def __call__(
        self,
        input_dto: ConfirmTelegramLinkInput,
    ) -> Result[ConfirmTelegramLinkOutput, AppError]:
        key = f"link:{input_dto.token}"

        raw = await self._token_store.get(key)
        if raw is None:
            return Err(AppError.TOKEN_INVALID)

        try:
            payload = json.loads(raw)
            user_id = UserId(payload["user_id"])
        except (KeyError, ValueError, TypeError, json.JSONDecodeError):
            return Err(AppError.TOKEN_INVALID)

        provider_identity = str(input_dto.telegram_id)

        existing = await self._identity_repo.get_by_provider(
            "telegram",
            provider_identity,
        )
        match existing:
            case Ok(identity):
                if identity.user_id == user_id:
                    return Ok(
                        ConfirmTelegramLinkOutput(
                            user_id=user_id,
                            identity=identity,
                        )
                    )
                return Err(AppError.IDENTITY_CONFLICT)
            case Err(err) if err is AppError.NOT_FOUND:
                pass
            case Err(err):
                return Err(err)

        tenant_id = TenantContext.get() or DEFAULT_TENANT_ID
        identity = UserIdentity(
            id=mk_identity_id(),
            user_id=user_id,
            provider="telegram",
            provider_identity=provider_identity,
            tenant_id=tenant_id,
        )

        save_result = await self._identity_repo.save(identity)
        if save_result.is_err():
            return Err(save_result.error)

        await self._token_store.delete(key)

        return Ok(
            ConfirmTelegramLinkOutput(
                user_id=user_id,
                identity=identity,
            )
        )
