"""Gamification repository port."""

from __future__ import annotations

from datetime import date
from typing import Protocol, runtime_checkable

from domain.entities.gamification import (
    Achievement,
    DailyCheckin,
    UserAchievement,
    UserGamification,
)
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result


@runtime_checkable
class GamificationRepo(Protocol):
    async def get_user_state(self, user_id: UserId) -> Result[UserGamification, AppError]: ...

    async def record_checkin(
        self,
        state: UserGamification,
        checkin: DailyCheckin,
        achievements: list[UserAchievement],
    ) -> Result[tuple[UserGamification, DailyCheckin], AppError]:
        """Atomically record a daily check-in.

        ``P2-4``: the state upsert, the ``DailyCheckin`` row and any freshly
        earned ``UserAchievement`` rows are written in a single database
        transaction.  A failure in any step rolls the whole write back, so the
        user state can never be updated without the corresponding check-in row
        (or vice versa).

        Returns the persisted ``state`` and ``checkin`` on success.
        """
        ...

    async def get_checkin_for_date(
        self,
        user_id: UserId,
        checkin_date: date,
    ) -> Result[DailyCheckin | None, AppError]: ...

    async def list_checkins(
        self,
        user_id: UserId,
        *,
        limit: int = 30,
        offset: int = 0,
    ) -> Result[list[DailyCheckin], AppError]: ...

    async def list_all_achievements(self) -> Result[list[Achievement], AppError]: ...

    async def list_user_achievements(self, user_id: UserId) -> Result[list[UserAchievement], AppError]: ...

    async def has_achievement(self, user_id: UserId, achievement_key: str) -> Result[bool, AppError]: ...
