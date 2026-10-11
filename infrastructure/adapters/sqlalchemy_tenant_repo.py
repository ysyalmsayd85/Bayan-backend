"""SQLAlchemy adapter for TenantRepo port.

SAAS TRANSFORMATION — Phase 1, S1
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.tenant_repo import TenantRepo
from domain.entities.tenant import Tenant
from infrastructure.adapters._mappers import tenant_from_orm, tenant_to_orm
from infrastructure.database.tenant_models import TenantModel
from presentation.api.middleware.metrics_middleware import TENANT_COUNT
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


class SqlalchemyTenantRepo(TenantRepo):
    """SQLAlchemy-backed implementation of ``TenantRepo``."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_by_id(
        self,
        tenant_id: TenantId,
    ) -> Result[Tenant, AppError]:
        try:
            async with self._session_factory() as session:
                model = await session.get(TenantModel, str(tenant_id))
            if model is None:
                return Err(AppError.NOT_FOUND)
            return Ok(tenant_from_orm(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[TenantRepo.get_by_id] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_by_slug(
        self,
        slug: str,
    ) -> Result[Tenant, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(TenantModel).where(TenantModel.slug == slug)
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Err(AppError.NOT_FOUND)
            return Ok(tenant_from_orm(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[TenantRepo.get_by_slug] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def save(
        self,
        tenant: Tenant,
    ) -> Result[None, AppError]:
        try:
            values = tenant_to_orm(tenant)
            async with self._session_factory() as session:
                existing = await session.get(TenantModel, str(tenant.id))
                if existing:
                    for key, val in values.items():
                        setattr(existing, key, val)
                else:
                    session.add(TenantModel(**values))
                await session.commit()
            return Ok(None)
        except IntegrityError as exc:
            logger.error("[TenantRepo.save] Integrity error (likely duplicate slug): %s", exc)
            return Err(AppError.CONFLICT)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[TenantRepo.save] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete(
        self,
        tenant_id: TenantId,
    ) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                model = await session.get(TenantModel, str(tenant_id))
                if model is None:
                    return Err(AppError.NOT_FOUND)
                await session.delete(model)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[TenantRepo.delete] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_all(
        self,
    ) -> Result[list[Tenant], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(TenantModel).order_by(TenantModel.created_at)
                result = await session.execute(stmt)
                models = result.scalars().all()
            tenants = [tenant_from_orm(m) for m in models]
            TENANT_COUNT.set(len(tenants))
            return Ok(tenants)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[TenantRepo.list_all] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
