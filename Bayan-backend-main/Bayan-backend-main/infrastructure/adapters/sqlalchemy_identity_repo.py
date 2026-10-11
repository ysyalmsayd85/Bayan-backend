"""SQLAlchemy adapter for IdentityRepo port.

BAYAN AUTH MIGRATION — Phase 4, Batch 4.A
──────────────────────────────────────────
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.identity_repo import IdentityRepo
from domain.entities.user_identity import UserIdentity
from infrastructure.adapters._mappers import user_identity_from_orm, user_identity_to_orm
from infrastructure.database.auth_models import UserIdentityModel
from shared.errors import AppError
from shared.ids import IdentityId, UserId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)


class SqlalchemyIdentityRepo(IdentityRepo):
    """SQLAlchemy-backed implementation of ``IdentityRepo``."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_by_id(
        self,
        identity_id: IdentityId,
    ) -> Result[UserIdentity, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                if tenant_id is not None:
                    stmt = select(UserIdentityModel).where(
                        UserIdentityModel.id == str(identity_id),
                        UserIdentityModel.tenant_id == str(tenant_id),
                    )
                    result = await session.execute(stmt)
                    model = result.scalar_one_or_none()
                else:
                    model = await session.get(UserIdentityModel, str(identity_id))
            if model is None:
                return Err(AppError.NOT_FOUND)
            return Ok(user_identity_from_orm(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[IdentityRepo.get_by_id] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_by_provider(
        self,
        provider: str,
        provider_identity: str,
    ) -> Result[UserIdentity, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(UserIdentityModel).where(
                    UserIdentityModel.provider == provider,
                    UserIdentityModel.provider_identity == provider_identity,
                )
                if tenant_id is not None:
                    stmt = stmt.where(UserIdentityModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Err(AppError.NOT_FOUND)
            return Ok(user_identity_from_orm(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[IdentityRepo.get_by_provider] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_by_user_id(
        self,
        user_id: UserId,
    ) -> Result[list[UserIdentity], AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(UserIdentityModel).where(
                    UserIdentityModel.user_id == str(user_id),
                )
                if tenant_id is not None:
                    stmt = stmt.where(UserIdentityModel.tenant_id == str(tenant_id))
                stmt = stmt.order_by(UserIdentityModel.created_at)
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok([user_identity_from_orm(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[IdentityRepo.get_by_user_id] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def save(
        self,
        identity: UserIdentity,
    ) -> Result[None, AppError]:
        tenant_id = TenantContext.get()
        try:
            values = user_identity_to_orm(identity)
            if tenant_id is not None:
                values["tenant_id"] = str(tenant_id)
            async with self._session_factory() as session:
                if tenant_id is not None:
                    stmt = select(UserIdentityModel).where(
                        UserIdentityModel.id == str(identity.id),
                        UserIdentityModel.tenant_id == str(tenant_id),
                    )
                    result = await session.execute(stmt)
                    existing = result.scalar_one_or_none()
                else:
                    existing = await session.get(UserIdentityModel, str(identity.id))
                if existing:
                    for key, val in values.items():
                        setattr(existing, key, val)
                else:
                    session.add(UserIdentityModel(**values))
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[IdentityRepo.save] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete(
        self,
        identity_id: IdentityId,
    ) -> Result[None, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                if tenant_id is not None:
                    stmt = select(UserIdentityModel).where(
                        UserIdentityModel.id == str(identity_id),
                        UserIdentityModel.tenant_id == str(tenant_id),
                    )
                    result = await session.execute(stmt)
                    model = result.scalar_one_or_none()
                else:
                    model = await session.get(UserIdentityModel, str(identity_id))
                if model is None:
                    return Err(AppError.NOT_FOUND)
                await session.delete(model)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[IdentityRepo.delete] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_all_by_provider(
        self,
        provider: str,
    ) -> Result[list[UserIdentity], AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(UserIdentityModel).where(UserIdentityModel.provider == provider)
                if tenant_id is not None:
                    stmt = stmt.where(UserIdentityModel.tenant_id == str(tenant_id))
                stmt = stmt.order_by(UserIdentityModel.created_at)
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok([user_identity_from_orm(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[IdentityRepo.get_all_by_provider] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
