"""SQLAlchemy adapter for gamification repo."""

from __future__ import annotations

import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from domain.entities.gamification import (
    Achievement,
    DailyCheckin,
    UserAchievement,
    UserGamification,
)
from infrastructure.database.gamification_models import (
    AchievementModel,
    DailyCheckinModel,
    UserAchievementModel,
    UserGamificationModel,
)
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger("bayan.gamification.repo")

DEFAULT_TENANT = "00000000000000000000000000000000"


class SqlalchemyGamificationRepo:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_user_state(self, user_id: UserId) -> Result[UserGamification, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(UserGamificationModel).where(
                    UserGamificationModel.user_id == str(user_id),
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(UserGamificationModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Ok(UserGamification(user_id=user_id))
            return Ok(
                UserGamification(
                    user_id=UserId(model.user_id),
                    current_streak=model.current_streak,
                    longest_streak=model.longest_streak,
                    total_points=model.total_points,
                    last_active_date=model.last_active_date,
                    created_at=model.created_at,
                    updated_at=model.updated_at,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[GamificationRepo.get_user_state] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def record_checkin(
        self,
        state: UserGamification,
        checkin: DailyCheckin,
        achievements: list[UserAchievement],
    ) -> Result[tuple[UserGamification, DailyCheckin], AppError]:
        """Atomically record a daily check-in (P2-4)."""
        try:
            tenant_id = TenantContext.get()
            async with self._session_factory() as session, session.begin():
                stmt = select(UserGamificationModel).where(
                    UserGamificationModel.user_id == str(state.user_id),
                )
                if tenant_id is not None:
                    stmt = stmt.where(UserGamificationModel.tenant_id == str(tenant_id))
                model = (await session.execute(stmt)).scalar_one_or_none()
                if model is None:
                    model = UserGamificationModel(
                        user_id=str(state.user_id),
                        current_streak=state.current_streak,
                        longest_streak=state.longest_streak,
                        total_points=state.total_points,
                        last_active_date=state.last_active_date,
                    )
                    if tenant_id is not None:
                        model.tenant_id = str(tenant_id)
                    session.add(model)
                else:
                    model.current_streak = state.current_streak
                    model.longest_streak = state.longest_streak
                    model.total_points = state.total_points
                    model.last_active_date = state.last_active_date

                checkin_model = DailyCheckinModel(
                    id=checkin.id,
                    user_id=str(checkin.user_id),
                    checkin_date=checkin.checkin_date,
                    points_earned=checkin.points_earned,
                )
                if tenant_id is not None:
                    checkin_model.tenant_id = str(tenant_id)
                session.add(checkin_model)
                for ua in achievements:
                    ua_model = UserAchievementModel(
                        user_id=str(ua.user_id),
                        achievement_id=ua.achievement_id,
                    )
                    if tenant_id is not None:
                        ua_model.tenant_id = str(tenant_id)
                    session.add(ua_model)
            return Ok((state, checkin))
        except IntegrityError:
            return Err(AppError.CONFLICT)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[GamificationRepo.record_checkin] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_checkin_for_date(
        self,
        user_id: UserId,
        checkin_date: date,
    ) -> Result[DailyCheckin | None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(DailyCheckinModel).where(
                    DailyCheckinModel.user_id == str(user_id),
                    DailyCheckinModel.checkin_date == checkin_date,
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(DailyCheckinModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Ok(None)
            return Ok(
                DailyCheckin(
                    id=model.id,
                    user_id=UserId(model.user_id),
                    checkin_date=model.checkin_date,
                    points_earned=model.points_earned,
                    created_at=model.created_at,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[GamificationRepo.get_checkin_for_date] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_checkins(
        self,
        user_id: UserId,
        *,
        limit: int = 30,
        offset: int = 0,
    ) -> Result[list[DailyCheckin], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(DailyCheckinModel)
                    .where(DailyCheckinModel.user_id == str(user_id))
                    .order_by(DailyCheckinModel.checkin_date.desc())
                    .limit(limit)
                    .offset(offset)
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(DailyCheckinModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok(
                [
                    DailyCheckin(
                        id=m.id,
                        user_id=UserId(m.user_id),
                        checkin_date=m.checkin_date,
                        points_earned=m.points_earned,
                        created_at=m.created_at,
                    )
                    for m in models
                ]
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[GamificationRepo.list_checkins] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_all_achievements(self) -> Result[list[Achievement], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(AchievementModel).order_by(AchievementModel.points.asc())
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(
                        (AchievementModel.tenant_id == str(tenant_id)) | (AchievementModel.tenant_id == DEFAULT_TENANT)
                    )
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok(
                [
                    Achievement(
                        id=m.id,
                        key=m.key,
                        title=m.title,
                        description=m.description,
                        icon=m.icon,
                        points=m.points,
                        created_at=m.created_at,
                    )
                    for m in models
                ]
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[GamificationRepo.list_all_achievements] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_user_achievements(self, user_id: UserId) -> Result[list[UserAchievement], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(UserAchievementModel).where(
                    UserAchievementModel.user_id == str(user_id),
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(UserAchievementModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok(
                [
                    UserAchievement(
                        user_id=UserId(m.user_id),
                        achievement_id=m.achievement_id,
                        earned_at=m.earned_at,
                    )
                    for m in models
                ]
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[GamificationRepo.list_user_achievements] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def has_achievement(self, user_id: UserId, achievement_key: str) -> Result[bool, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(UserAchievementModel)
                    .join(AchievementModel, UserAchievementModel.achievement_id == AchievementModel.id)
                    .where(
                        UserAchievementModel.user_id == str(user_id),
                        AchievementModel.key == achievement_key,
                    )
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(
                        (AchievementModel.tenant_id == str(tenant_id)) | (AchievementModel.tenant_id == DEFAULT_TENANT)
                    )
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            return Ok(model is not None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[GamificationRepo.has_achievement] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
