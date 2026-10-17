"""SQLAlchemy adapter for UserRepo port (central user accounts).

BAYAN AUTH MIGRATION — Phase 4, Batch 4.A
──────────────────────────────────────────
Implements the ``UserRepo`` port against the new ``user_accounts`` table.
Replaces the legacy ``PostgresUserRepo`` when the migration to central
accounts is complete (Phase 11).
"""

from __future__ import annotations

import logging
import uuid as _uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from application.ports.repositories.user_repo import UserRepo
from domain.entities.user import User
from domain.entities.user_profile import UserProfile
from infrastructure.adapters._mappers import (
    user_account_from_orm,
    user_account_to_orm,
    user_profile_from_orm,
    user_profile_to_orm,
)
from infrastructure.database.auth_models import (
    UserAccountModel,
    UserIdentityModel,
    UserProfileModel,
)
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext
from shared.time_utils import to_naive_utc, utc_now

logger = logging.getLogger(__name__)

# Matches UUID-4 strings (with or without hyphens) for SQL-level filtering.
_UUID_RE = r"^[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}$"


def _is_valid_uuid(value: str | None) -> bool:
    if value is None:
        return False
    try:
        _uuid.UUID(value)
        return True
    except (ValueError, AttributeError):
        return False


class SqlalchemyUserAccountRepo(UserRepo):
    """SQLAlchemy-backed implementation of ``UserRepo`` for the new
    ``user_accounts`` table.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def list_users(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> Result[tuple[list[User], int], AppError]:
        tenant_id = TenantContext.get()
        if page < 1 or page_size < 1:
            return Err(AppError.INVALID_INPUT)
        effective_size = min(page_size, 100)
        offset = (page - 1) * effective_size
        try:
            _valid_id = UserAccountModel.id.op("~")(_UUID_RE)
            async with self._session_factory() as session:
                count_stmt = select(func.count(UserAccountModel.id)).where(_valid_id)
                if tenant_id is not None:
                    count_stmt = count_stmt.where(UserAccountModel.tenant_id == str(tenant_id))
                count_result = await session.execute(count_stmt)
                total = count_result.scalar() or 0

                stmt = (
                    select(UserAccountModel)
                    .options(
                        selectinload(UserAccountModel.profile),
                        selectinload(UserAccountModel.identities),
                        selectinload(UserAccountModel.roles),
                    )
                    .where(_valid_id)
                    .order_by(UserAccountModel.created_at.desc())
                )
                if tenant_id is not None:
                    stmt = stmt.where(UserAccountModel.tenant_id == str(tenant_id))
                stmt = stmt.offset(offset).limit(effective_size)
                result = await session.execute(stmt)
                models = result.scalars().all()
            users = []
            for m in models:
                try:
                    users.append(user_account_from_orm(m))
                except (ValueError, TypeError):
                    logger.warning(
                        "[UserAccountRepo.list_users] skipping row with invalid id: %s",
                        m.id,
                    )
            return Ok((users, total))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserAccountRepo.list_users] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    def _identity_tenant_scope(self) -> str | None:
        """Return the tenant to scope identity lookups to, or ``None`` for global.

        Email/login-based identity resolution (``get_by_email``, ``get_by_id``,
        ``get_by_identity``) must be visible across tenants: registration places
        every user in its own freshly-created (non-default) tenant, so a login
        that scoped the lookup to the anonymous default tenant could never
        resolve the account.  These lookups therefore apply a tenant filter only
        when an *explicit, non-default* tenant is active, which preserves
        cross-tenant isolation for authenticated sessions (P2-5) while keeping
        anonymous/system-level identity resolution working.
        """
        tenant_id = TenantContext.get()
        if tenant_id is None or tenant_id == DEFAULT_TENANT_ID:
            return None
        return str(tenant_id)

    async def get_by_email(self, email: str) -> Result[User, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(UserAccountModel).where(
                    func.lower(UserAccountModel.email) == email.lower(),
                )
                tenant_id = self._identity_tenant_scope()
                if tenant_id is not None:
                    stmt = stmt.where(UserAccountModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Err(AppError.NOT_FOUND)
            return Ok(user_account_from_orm(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserAccountRepo.get_by_email] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_by_id(self, user_id: UserId) -> Result[User, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(UserAccountModel).where(UserAccountModel.id == str(user_id))
                tenant_id = self._identity_tenant_scope()
                if tenant_id is not None:
                    stmt = stmt.where(UserAccountModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Err(AppError.NOT_FOUND)
            return Ok(user_account_from_orm(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserAccountRepo.get_by_id] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_user_preferences(
        self,
        user_id: UserId,
    ) -> Result[UserProfile, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                if tenant_id is not None:
                    stmt = select(UserProfileModel).where(
                        UserProfileModel.user_id == str(user_id),
                        UserProfileModel.tenant_id == str(tenant_id),
                    )
                    result = await session.execute(stmt)
                    model = result.scalar_one_or_none()
                else:
                    model = await session.get(UserProfileModel, str(user_id))
            if model is None:
                tid = tenant_id or DEFAULT_TENANT_ID
                return Ok(UserProfile(tenant_id=tid, user_id=user_id))
            return Ok(user_profile_from_orm(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserAccountRepo.get_user_preferences] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_count(self) -> Result[int, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(func.count(UserAccountModel.id))
                if tenant_id is not None:
                    stmt = stmt.where(UserAccountModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                count = result.scalar() or 0
            return Ok(count)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserAccountRepo.get_count] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_count_created_since(
        self,
        since: datetime,
    ) -> Result[int, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(func.count(UserAccountModel.id)).where(
                    UserAccountModel.created_at >= since,
                )
                if tenant_id is not None:
                    stmt = stmt.where(UserAccountModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                count = result.scalar() or 0
            return Ok(count)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserAccountRepo.get_count_created_since] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_banned_count(self) -> Result[int, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(func.count(UserAccountModel.id)).where(
                    UserAccountModel.status == "banned",
                )
                if tenant_id is not None:
                    stmt = stmt.where(UserAccountModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                count = result.scalar() or 0
            return Ok(count)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserAccountRepo.get_banned_count] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_by_identity(
        self,
        provider: str,
        provider_identity: str,
    ) -> Result[UserId, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(UserIdentityModel.user_id).where(
                    UserIdentityModel.provider == provider,
                    UserIdentityModel.provider_identity == provider_identity,
                )
                if tenant_id is not None:
                    stmt = stmt.where(UserIdentityModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                row = result.one_or_none()
            if row is None:
                return Err(AppError.NOT_FOUND)
            return Ok(UserId(str(row[0])))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserAccountRepo.get_by_identity] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def save(self, user: User) -> Result[None, AppError]:
        try:
            user_vals = user_account_to_orm(user)
            async with self._session_factory() as session:
                existing = await session.get(UserAccountModel, str(user.id))
                if existing:
                    for key, val in user_vals.items():
                        setattr(existing, key, val)
                else:
                    session.add(UserAccountModel(**user_vals))
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserAccountRepo.save] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def save_user_preferences(
        self,
        user_id: UserId,
        profile: UserProfile,
    ) -> Result[None, AppError]:
        tenant_id = TenantContext.get()
        try:
            profile_vals = user_profile_to_orm(profile)
            async with self._session_factory() as session:
                if tenant_id is not None:
                    stmt = select(UserProfileModel).where(
                        UserProfileModel.user_id == str(user_id),
                        UserProfileModel.tenant_id == str(tenant_id),
                    )
                    result = await session.execute(stmt)
                    existing = result.scalar_one_or_none()
                else:
                    existing = await session.get(UserProfileModel, str(user_id))
                if existing:
                    for key, val in profile_vals.items():
                        if key == "tenant_id":
                            continue
                        setattr(existing, key, val)
                else:
                    session.add(UserProfileModel(**profile_vals))
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserAccountRepo.save_user_preferences] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_pending_deletion_users(
        self,
        older_than_days: int = 30,
    ) -> Result[list[User], AppError]:
        tenant_id = TenantContext.get()
        try:
            # ``deleted_at`` is TIMESTAMP WITHOUT TIME ZONE (naive UTC), so the
            # bound cutoff must be naive too — binding an aware datetime makes
            # asyncpg raise "can't subtract offset-naive and offset-aware
            # datetimes" and the purge job returns UNAVAILABLE (nothing purged).
            cutoff = to_naive_utc(utc_now() - timedelta(days=older_than_days))
            async with self._session_factory() as session:
                stmt = select(UserAccountModel).where(
                    UserAccountModel.status == "pending_deletion",
                    UserAccountModel.deleted_at.isnot(None),
                    UserAccountModel.deleted_at < cutoff,
                )
                if tenant_id is not None:
                    stmt = stmt.where(UserAccountModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok([user_account_from_orm(m) for m in models if _is_valid_uuid(m.id)])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserAccountRepo.get_pending_deletion] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete(self, user_id: UserId) -> Result[None, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                if tenant_id is not None:
                    stmt = select(UserAccountModel).where(
                        UserAccountModel.id == str(user_id),
                        UserAccountModel.tenant_id == str(tenant_id),
                    )
                    result = await session.execute(stmt)
                    model = result.scalar_one_or_none()
                else:
                    model = await session.get(UserAccountModel, str(user_id))
                if model is None:
                    return Ok(None)
                await session.delete(model)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserAccountRepo.delete] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
