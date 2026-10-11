"""SQLAlchemy adapter for SessionRepo port.

BAYAN AUTH MIGRATION — Phase 4, Batch 4.B
──────────────────────────────────────────
"""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import delete as sa_delete
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.session_repo import SessionRepo
from domain.entities.user_session import UserSession
from infrastructure.adapters._mappers import user_session_from_orm, user_session_to_orm
from infrastructure.database.auth_models import UserSessionModel
from shared.errors import AppError
from shared.ids import SessionId, UserId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext
from shared.time_utils import to_naive_utc

logger = logging.getLogger(__name__)


class SqlalchemySessionRepo(SessionRepo):
    """SQLAlchemy-backed implementation of ``SessionRepo``."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_by_id(
        self,
        session_id: SessionId,
    ) -> Result[UserSession, AppError]:
        try:
            async with self._session_factory() as session:
                model = await session.get(UserSessionModel, str(session_id))
            if model is None:
                return Err(AppError.NOT_FOUND)
            return Ok(user_session_from_orm(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SessionRepo.get_by_id] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_active_by_user_id(
        self,
        user_id: UserId,
    ) -> Result[list[UserSession], AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(UserSessionModel).where(
                    UserSessionModel.user_id == str(user_id),
                    UserSessionModel.revoked_at.is_(None),
                    UserSessionModel.expires_at > func.now(),
                )
                if tenant_id is not None:
                    stmt = stmt.where(UserSessionModel.tenant_id == str(tenant_id))
                stmt = stmt.order_by(UserSessionModel.issued_at.desc())
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok([user_session_from_orm(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SessionRepo.get_active_by_user_id] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def save(
        self,
        session: UserSession,
    ) -> Result[None, AppError]:
        try:
            values = user_session_to_orm(session)
            async with self._session_factory() as sess:
                existing = await sess.get(UserSessionModel, str(session.id))
                if existing:
                    for key, val in values.items():
                        setattr(existing, key, val)
                else:
                    sess.add(UserSessionModel(**values))
                await sess.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SessionRepo.save] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def rotate_session_token(
        self,
        session_id: SessionId,
        expected_refresh_token_hash: str,
        new_refresh_token_hash: str,
        new_expires_at: datetime,
    ) -> Result[UserSession, AppError]:
        """Atomically swap a session's stored refresh hash (H-001 race fix).

        The whole verify-and-rotate is collapsed into a single
        ``UPDATE ... WHERE refresh_token_hash = :expected RETURNING *``.
        PostgreSQL (and a local session-level lock) guarantee that only one
        concurrent refresher sees its row updated; the other updates 0 rows
        and gets ``Err(CONFLICT)``.  This removes the check-then-act window in
        the old ``get_by_id`` + ``save`` flow.
        """
        try:
            # Store the rotated hash in the ``current:previous`` format so the
            # stale-token grace window survives rotation.
            current_hash = expected_refresh_token_hash.split(":", 1)[0]
            new_stored = f"{new_refresh_token_hash}:{current_hash}"
            expires = to_naive_utc(new_expires_at) if isinstance(new_expires_at, datetime) else new_expires_at

            async with self._session_factory() as sess:
                stmt = (
                    update(UserSessionModel)
                    .where(
                        UserSessionModel.id == str(session_id),
                        UserSessionModel.refresh_token_hash == expected_refresh_token_hash,
                        UserSessionModel.revoked_at.is_(None),
                    )
                    .values(
                        refresh_token_hash=new_stored,
                        expires_at=expires,
                    )
                    .returning(UserSessionModel)
                )
                result = await sess.execute(stmt)
                model = result.scalars().first()
                await sess.commit()

                if model is None:
                    return Err(AppError.CONFLICT)
                return Ok(user_session_from_orm(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SessionRepo.rotate_session_token] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def revoke_all_for_user(
        self,
        user_id: UserId,
    ) -> Result[int, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as sess:
                stmt = (
                    update(UserSessionModel)
                    .where(
                        UserSessionModel.user_id == str(user_id),
                        UserSessionModel.revoked_at.is_(None),
                    )
                    .values(revoked_at=func.now())
                )
                if tenant_id is not None:
                    stmt = stmt.where(UserSessionModel.tenant_id == str(tenant_id))
                result = await sess.execute(stmt)
                await sess.commit()
            return Ok(result.rowcount)  # type: ignore[attr-defined]
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SessionRepo.revoke_all_for_user] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete_expired_sessions(self) -> Result[int, AppError]:
        try:
            async with self._session_factory() as sess:
                stmt = sa_delete(UserSessionModel).where(
                    UserSessionModel.expires_at < func.now(),
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(UserSessionModel.tenant_id == str(tenant_id))
                result = await sess.execute(stmt)
                await sess.commit()
            return Ok(result.rowcount)  # type: ignore[attr-defined]
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SessionRepo.delete_expired] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
