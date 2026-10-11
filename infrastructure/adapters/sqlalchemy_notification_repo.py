from __future__ import annotations

import logging

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.notification_repo import NotificationRepo
from domain.entities.notification import Notification, NotificationPreference
from infrastructure.database.notification_models import NotificationModel, NotificationPreferenceModel
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


class SqlalchemyNotificationRepo(NotificationRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def list_by_user(
        self, user_id: UserId, limit: int = 50, offset: int = 0
    ) -> Result[list[Notification], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(NotificationModel)
                    .where(NotificationModel.user_id == str(user_id))
                    .order_by(NotificationModel.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok(
                [
                    Notification(
                        id=m.id,
                        user_id=UserId(m.user_id),
                        type=m.type,
                        title=m.title,
                        body=m.body,
                        is_read=m.is_read,
                        payload=m.payload,
                        created_at=m.created_at,
                    )
                    for m in models
                ]
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[NotificationRepo.list_by_user] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def count_by_user(self, user_id: UserId) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(func.count())
                    .select_from(NotificationModel)
                    .where(
                        NotificationModel.user_id == str(user_id),
                    )
                )
                result = await session.execute(stmt)
            return Ok(result.scalar() or 0)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[NotificationRepo.count_by_user] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def unread_count(self, user_id: UserId) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(func.count())
                    .select_from(NotificationModel)
                    .where(
                        NotificationModel.user_id == str(user_id),
                        NotificationModel.is_read.is_(False),
                    )
                )
                result = await session.execute(stmt)
            return Ok(result.scalar() or 0)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[NotificationRepo.unread_count] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_by_id(self, notification_id: str) -> Result[Notification, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(NotificationModel).where(NotificationModel.id == notification_id)
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Err(AppError.NOT_FOUND)
            return Ok(
                Notification(
                    id=model.id,
                    user_id=UserId(model.user_id),
                    type=model.type,
                    title=model.title,
                    body=model.body,
                    is_read=model.is_read,
                    payload=model.payload,
                    created_at=model.created_at,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[NotificationRepo.get_by_id] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def mark_read(self, notification_id: str, user_id: UserId) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    update(NotificationModel)
                    .where(
                        NotificationModel.id == notification_id,
                        NotificationModel.user_id == str(user_id),
                    )
                    .values(is_read=True)
                )
                result = await session.execute(stmt)
                await session.commit()
                if result.rowcount == 0:
                    return Err(AppError.NOT_FOUND)
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[NotificationRepo.mark_read] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def mark_all_read(self, user_id: UserId) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    update(NotificationModel)
                    .where(
                        NotificationModel.user_id == str(user_id),
                        NotificationModel.is_read.is_(False),
                    )
                    .values(is_read=True)
                )
                result = await session.execute(stmt)
                await session.commit()
            return Ok(result.rowcount)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[NotificationRepo.mark_all_read] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete(self, notification_id: str, user_id: UserId) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = delete(NotificationModel).where(
                    NotificationModel.id == notification_id,
                    NotificationModel.user_id == str(user_id),
                )
                result = await session.execute(stmt)
                await session.commit()
                if result.rowcount == 0:
                    return Err(AppError.NOT_FOUND)
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[NotificationRepo.delete] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def create(self, notification: Notification) -> Result[Notification, AppError]:
        try:
            async with self._session_factory() as session:
                model = NotificationModel(
                    id=notification.id,
                    user_id=str(notification.user_id),
                    type=notification.type,
                    title=notification.title,
                    body=notification.body,
                    is_read=notification.is_read,
                    payload=notification.payload or {},
                )
                session.add(model)
                await session.commit()
            return Ok(notification)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[NotificationRepo.create] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_preferences(self, user_id: UserId) -> Result[list[NotificationPreference], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(NotificationPreferenceModel).where(
                    NotificationPreferenceModel.user_id == str(user_id),
                )
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok(
                [NotificationPreference(user_id=UserId(m.user_id), type=m.type, enabled=m.enabled) for m in models]
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[NotificationRepo.get_preferences] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def update_preference(self, preference: NotificationPreference) -> Result[NotificationPreference, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(NotificationPreferenceModel).where(
                    NotificationPreferenceModel.user_id == str(preference.user_id),
                    NotificationPreferenceModel.type == preference.type,
                )
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
                if model is None:
                    model = NotificationPreferenceModel(
                        user_id=str(preference.user_id),
                        type=preference.type,
                        enabled=preference.enabled,
                    )
                    session.add(model)
                else:
                    model.enabled = preference.enabled
                await session.commit()
            return Ok(preference)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[NotificationRepo.update_preference] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
