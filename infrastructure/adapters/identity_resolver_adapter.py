"""IdentityResolver adapter — SQLAlchemy-backed ACL bridge.

BAYAN AUTH MIGRATION — Phase 11, Batch 11.B
────────────────────────────────────────────
Implements ``IdentityResolverPort`` against the new auth tables
(``user_identities``, ``user_accounts``) with an optional fallback
to the legacy ``users`` table for pre-migration data.

This adapter is the LAST point where provider-specific IDs appear.
Every layer above speaks ``UserId``.
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.auth.identity_resolver import IdentityResolverPort
from infrastructure.database.auth_models import (
    UserAccountModel,
    UserIdentityModel,
)
from infrastructure.database.models import UserModel
from shared.errors import AppError
from shared.ids import GoogleSub, TelegramId, UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


class SqlalchemyIdentityResolver(IdentityResolverPort):
    """Resolves legacy provider IDs to central UserIds via SQLAlchemy.

    Queries the new ``user_identities`` table first.  When the identity
    is not found and ``fallback_to_legacy`` is True, falls back to the
    legacy ``users`` table (which uses ``telegram_id`` as the lookup
    key and returns ``users.id`` as the UserId).

    This fallback supports incremental migration: old code continues to
    work while the backfill (Phase 11.A) is still running.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        fallback_to_legacy: bool = True,
    ) -> None:
        self._session_factory = session_factory
        self._fallback_to_legacy = fallback_to_legacy

    async def resolve_telegram(self, telegram_id: TelegramId) -> Result[UserId, AppError]:
        provider_id = str(telegram_id)
        try:
            async with self._session_factory() as session:
                stmt = select(UserIdentityModel).where(
                    UserIdentityModel.provider == "telegram",
                    UserIdentityModel.provider_identity == provider_id,
                )
                result = await session.execute(stmt)
                identity = result.scalar_one_or_none()
                if identity is not None:
                    return Ok(UserId(identity.user_id))

                if not self._fallback_to_legacy:
                    return Err(AppError.NOT_FOUND)

                legacy = await session.get(UserModel, provider_id)
                if legacy is None:
                    legacy_stmt = select(UserModel).where(
                        UserModel.telegram_id == int(provider_id),
                    )
                    legacy_result = await session.execute(legacy_stmt)
                    legacy = legacy_result.scalar_one_or_none()

                if legacy is None:
                    return Err(AppError.NOT_FOUND)

                return Ok(UserId(legacy.id))
        except OSError as exc:
            logger.error("[IdentityResolver.resolve_telegram] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def resolve_google(self, google_sub: GoogleSub) -> Result[UserId, AppError]:
        provider_id = str(google_sub)
        try:
            async with self._session_factory() as session:
                stmt = select(UserIdentityModel).where(
                    UserIdentityModel.provider == "google",
                    UserIdentityModel.provider_identity == provider_id,
                )
                result = await session.execute(stmt)
                identity = result.scalar_one_or_none()
                if identity is not None:
                    return Ok(UserId(identity.user_id))

                if not self._fallback_to_legacy:
                    return Err(AppError.NOT_FOUND)

                legacy_stmt = select(UserModel).where(UserModel.id == provider_id)
                legacy_result = await session.execute(legacy_stmt)
                legacy = legacy_result.scalar_one_or_none()

                if legacy is None:
                    return Err(AppError.NOT_FOUND)

                return Ok(UserId(legacy.id))
        except OSError as exc:
            logger.error("[IdentityResolver.resolve_google] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def user_exists(self, user_id: UserId) -> Result[bool, AppError]:
        try:
            async with self._session_factory() as session:
                account = await session.get(UserAccountModel, str(user_id))
                if account is not None:
                    return Ok(True)

                if not self._fallback_to_legacy:
                    return Ok(False)

                legacy = await session.get(UserModel, str(user_id))
                return Ok(legacy is not None)
        except OSError as exc:
            logger.error("[IdentityResolver.user_exists] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
