"""SQLAlchemy adapter for ApiKeyRepo port.

SAAS TRANSFORMATION — Phase 3, S14
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.api_key_repo import ApiKeyRepo
from domain.entities.api_key import ApiKey
from domain.value_objects.api_key_scope import ApiKeyScope
from infrastructure.database.api_key_models import ApiKeyModel
from shared.errors import AppError
from shared.ids import TenantId, UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


class SqlalchemyApiKeyRepo(ApiKeyRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_by_id(self, key_id: str) -> Result[ApiKey, AppError]:
        try:
            async with self._session_factory() as session:
                model = await session.get(ApiKeyModel, key_id)
            if model is None:
                return Err(AppError.NOT_FOUND)
            return Ok(_from_orm(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ApiKeyRepo.get_by_id] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_by_hash(self, key_hash: str) -> Result[ApiKey, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(ApiKeyModel).where(ApiKeyModel.key_hash == key_hash)
                model = (await session.execute(stmt)).scalar_one_or_none()
            if model is None:
                return Err(AppError.NOT_FOUND)
            return Ok(_from_orm(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ApiKeyRepo.get_by_hash] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_by_tenant(self, tenant_id: TenantId) -> Result[list[ApiKey], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(ApiKeyModel)
                    .where(
                        ApiKeyModel.tenant_id == str(tenant_id),
                    )
                    .order_by(ApiKeyModel.created_at.desc())
                )
                rows = (await session.execute(stmt)).scalars().all()
            return Ok([_from_orm(r) for r in rows])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ApiKeyRepo.list_by_tenant] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def save(self, key: ApiKey) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                model = await session.get(ApiKeyModel, key.id)
                if model is None:
                    model = ApiKeyModel(id=key.id)
                    session.add(model)
                model.tenant_id = str(key.tenant_id)
                model.created_by = str(key.created_by)
                model.name = key.name
                model.key_hash = key.key_hash
                model.key_prefix = key.key_prefix
                model.scopes = [s.value for s in key.scopes]
                model.is_active = key.is_active
                if key.last_used_at is not None:
                    model.last_used_at = key.last_used_at
                model.expires_at = key.expires_at
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ApiKeyRepo.save] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete(self, key_id: str) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                model = await session.get(ApiKeyModel, key_id)
                if model is None:
                    return Err(AppError.NOT_FOUND)
                await session.delete(model)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ApiKeyRepo.delete] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)


def _from_orm(model: ApiKeyModel) -> ApiKey:
    return ApiKey(
        id=model.id,
        tenant_id=TenantId(str(model.tenant_id)),
        created_by=UserId(str(model.created_by)),
        name=model.name,
        key_hash=model.key_hash,
        key_prefix=model.key_prefix,
        scopes=frozenset(ApiKeyScope(s) for s in (model.scopes or [])),
        is_active=model.is_active,
        created_at=model.created_at,
        last_used_at=model.last_used_at,
        expires_at=model.expires_at,
    )
