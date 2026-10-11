"""Daily check-in use case — streak tracking + achievement granting."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date

from application.ports.repositories.gamification_repo import GamificationRepo
from domain.entities.gamification import DailyCheckin, UserAchievement, UserGamification
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

_CHECKIN_POINTS = 10

_STREAK_ACHIEVEMENTS: dict[int, str] = {
    3: "streak_3",
    7: "streak_7",
    14: "streak_14",
    30: "streak_30",
    60: "streak_60",
    100: "streak_100",
}


@dataclass(frozen=True)
class DailyCheckinInput:
    user_id: UserId
    checkin_date: date | None = None


@dataclass(frozen=True)
class DailyCheckinOutput:
    state: UserGamification
    checkin: DailyCheckin
    new_achievements: list[str]


class DailyCheckinUseCase:
    def __init__(self, gamification_repo: GamificationRepo) -> None:
        self._repo = gamification_repo

    async def __call__(
        self,
        input_dto: DailyCheckinInput,
    ) -> Result[DailyCheckinOutput, AppError]:
        today = input_dto.checkin_date or date.today()

        existing = await self._repo.get_checkin_for_date(input_dto.user_id, today)
        if existing.is_err():
            return Err(existing.unwrap_err())
        if existing.unwrap() is not None:
            return Err(AppError.CONFLICT)

        state_result = await self._repo.get_user_state(input_dto.user_id)
        if state_result.is_err():
            return Err(state_result.unwrap_err())

        old_state = state_result.unwrap()
        new_state = old_state.with_checkin(checkin_date=today, points=_CHECKIN_POINTS)

        checkin = DailyCheckin(
            id=uuid.uuid4().hex,
            user_id=input_dto.user_id,
            checkin_date=today,
            points_earned=_CHECKIN_POINTS,
        )

        achievements_to_grant, new_achievements = await self._newly_earned_achievements(
            user_id=input_dto.user_id,
            new_state=new_state,
            old_state=old_state,
        )

        # P2-4: state upsert, checkin row and achievement grants are persisted
        # atomically in a single transaction — no partial writes.
        write_result = await self._repo.record_checkin(
            new_state,
            checkin,
            achievements_to_grant,
        )
        if write_result.is_err():
            return Err(write_result.unwrap_err())

        persisted_state, persisted_checkin = write_result.unwrap()
        return Ok(
            DailyCheckinOutput(
                state=persisted_state,
                checkin=persisted_checkin,
                new_achievements=new_achievements,
            )
        )

    async def _newly_earned_achievements(
        self,
        *,
        user_id: UserId,
        new_state: UserGamification,
        old_state: UserGamification,
    ) -> tuple[list[UserAchievement], list[str]]:
        """Determine which achievements are newly earned by this check-in.

        Returns the ``UserAchievement`` entities to persist together with the
        check-in, plus the keys granted (for the output).  Read failures here
        are non-fatal: an achievement is simply skipped rather than aborting
        the check-in.
        """
        keys: list[str] = [
            key
            for streak_len, key in _STREAK_ACHIEVEMENTS.items()
            if new_state.current_streak >= streak_len and old_state.current_streak < streak_len
        ]
        keys.append("first_checkin")

        achievements_to_grant: list[UserAchievement] = []
        granted_keys: list[str] = []
        for key in keys:
            has_result = await self._repo.has_achievement(user_id, key)
            if not has_result.is_ok() or has_result.unwrap():
                continue
            ach_result = await self._repo.list_all_achievements()
            if ach_result.is_err():
                continue
            for ach in ach_result.unwrap():
                if ach.key == key:
                    achievements_to_grant.append(UserAchievement(user_id=user_id, achievement_id=ach.id))
                    granted_keys.append(key)
                    break
        return achievements_to_grant, granted_keys
