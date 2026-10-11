"""SQLAlchemy adapter for TotpRepo port.

Phase 3.3 — Two-Factor Authentication.
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.totp_repo import TotpRepo
from domain.entities.user_totp import UserTotp
from infrastructure.database.auth_models import UserTotpModel
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)


def _totp_from_orm(m: UserTotpModel) -> UserTotp:
    return UserTotp(
        user_id=UserId(m.user_id),
        secret_encrypted=m.secret_encrypted,
        enabled=m.enabled,
        confirmed_at=m.confirmed_at,
        created_at=m.created_at,
    )


def _totp_to_orm(t: UserTotp) -> dict:
    return {
        "user_id": str(t.user_id),
        "tenant_id": str(TenantContext.get() or DEFAULT_TENANT_ID),
        "secret_encrypted": t.secret_encrypted,
        "enabled": t.enabled,
        "confirmed_at": t.confirmed_at,
    }


class SqlalchemyTotpRepo(TotpRepo):
    """SQLAlchemy-backed implementation of ``TotpRepo``."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_by_user_id(self, user_id: UserId) -> Result[UserTotp | None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(UserTotpModel).where(UserTotpModel.user_id == str(user_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Ok(None)
            return Ok(_totp_from_orm(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[TotpRepo.get_by_user_id] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def save(self, totp: UserTotp) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(UserTotpModel).where(UserTotpModel.user_id == str(totp.user_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
                if model is not None:
                    model.secret_encrypted = totp.secret_encrypted
                    model.enabled = totp.enabled
                    model.confirmed_at = totp.confirmed_at
                else:
                    model = UserTotpModel(**_totp_to_orm(totp))
                    session.add(model)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[TotpRepo.save] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete(self, user_id: UserId) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(UserTotpModel).where(UserTotpModel.user_id == str(user_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
                if model is not None:
                    await session.delete(model)
                    await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[TotpRepo.delete] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
