"""SQLAlchemy adapter for RecoveryCodeRepo port.

Phase 3.3 — Two-Factor Authentication.
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.recovery_code_repo import RecoveryCodeRepo
from domain.entities.recovery_code import RecoveryCode
from infrastructure.database.auth_models import RecoveryCodeModel
from shared.errors import AppError
from shared.ids import RecoveryCodeId, UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


def _recovery_code_from_orm(m: RecoveryCodeModel) -> RecoveryCode:
    return RecoveryCode(
        id=RecoveryCodeId(m.id),
        user_id=UserId(m.user_id),
        code_hash=m.code_hash,
        used=m.used,
        created_at=m.created_at,
    )


class SqlalchemyRecoveryCodeRepo(RecoveryCodeRepo):
    """SQLAlchemy-backed implementation of ``RecoveryCodeRepo``."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def create_many(self, codes: list[RecoveryCode]) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                for code in codes:
                    session.add(
                        RecoveryCodeModel(
                            id=str(code.id),
                            user_id=str(code.user_id),
                            code_hash=code.code_hash,
                            used=code.used,
                        )
                    )
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[RecoveryCodeRepo.create_many] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_unused_by_user_id(self, user_id: UserId) -> Result[list[RecoveryCode], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(RecoveryCodeModel)
                    .where(
                        RecoveryCodeModel.user_id == str(user_id),
                        RecoveryCodeModel.used == False,  # noqa: E712
                    )
                    .order_by(RecoveryCodeModel.created_at)
                )
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok([_recovery_code_from_orm(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[RecoveryCodeRepo.get_unused_by_user_id] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def find_and_mark_used(
        self,
        user_id: UserId,
        code_hash: str,
    ) -> Result[RecoveryCode | None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(RecoveryCodeModel).where(
                    RecoveryCodeModel.user_id == str(user_id),
                    RecoveryCodeModel.used == False,  # noqa: E712
                )
                result = await session.execute(stmt)
                models = result.scalars().all()
                for model in models:
                    if model.code_hash == code_hash:
                        model.used = True
                        await session.commit()
                        return Ok(_recovery_code_from_orm(model))
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[RecoveryCodeRepo.find_and_mark_used] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete_all_for_user(self, user_id: UserId) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(RecoveryCodeModel).where(
                    RecoveryCodeModel.user_id == str(user_id),
                )
                result = await session.execute(stmt)
                models = result.scalars().all()
                for model in models:
                    await session.delete(model)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[RecoveryCodeRepo.delete_all_for_user] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
