"""SQLAlchemy adapter for LoginEventRepo port.

BAYAN AUTH MIGRATION — Phase 4, Batch 4.B
──────────────────────────────────────────
"""

from __future__ import annotations

import logging

from sqlalchemy import desc, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.login_event_repo import LoginEventRepo
from domain.entities.login_event import LoginEvent
from infrastructure.adapters._mappers import login_event_from_orm, login_event_to_orm
from infrastructure.database.auth_models import LoginEventModel
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)


class SqlalchemyLoginEventRepo(LoginEventRepo):
    """SQLAlchemy-backed implementation of ``LoginEventRepo``."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def create(
        self,
        event: LoginEvent,
    ) -> Result[None, AppError]:
        tenant_id = TenantContext.get()
        try:
            values = login_event_to_orm(event)
            if tenant_id is not None:
                values["tenant_id"] = str(tenant_id)
            async with self._session_factory() as session:
                session.add(LoginEventModel(**values))
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LoginEventRepo.create] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_by_user_id(
        self,
        user_id: UserId,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> Result[list[LoginEvent], AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(LoginEventModel).where(LoginEventModel.user_id == str(user_id))
                if tenant_id is not None:
                    stmt = stmt.where(LoginEventModel.tenant_id == str(tenant_id))
                stmt = stmt.order_by(desc(LoginEventModel.attempted_at)).limit(limit).offset(offset)
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok([login_event_from_orm(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LoginEventRepo.get_by_user_id] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
