"""Gamification domain entities.

Immutable dataclasses following the same conventions as other Bayan entities.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from shared.ids import UserId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True)
class UserGamification:
    """Per-user gamification state — one row per user."""

    user_id: UserId
    current_streak: int = 0
    longest_streak: int = 0
    total_points: int = 0
    last_active_date: date | None = None
    created_at: UtcDatetime = field(default_factory=utc_now)
    updated_at: UtcDatetime = field(default_factory=utc_now)

    def with_checkin(self, *, checkin_date: date, points: int = 10) -> UserGamification:
        """Return a new state reflecting a daily check-in."""
        new_streak = 1
        if self.last_active_date is not None:
            diff = (checkin_date - self.last_active_date).days
            if diff == 1:
                new_streak = self.current_streak + 1
            elif diff == 0:
                new_streak = self.current_streak
            # diff > 1 → streak broken, reset to 1
        return UserGamification(
            user_id=self.user_id,
            current_streak=new_streak,
            longest_streak=max(self.longest_streak, new_streak),
            total_points=self.total_points + points,
            last_active_date=checkin_date,
            created_at=self.created_at,
            updated_at=utc_now(),
        )


@dataclass(frozen=True)
class DailyCheckin:
    """A single daily check-in record."""

    id: str
    user_id: UserId
    checkin_date: date
    points_earned: int = 10
    created_at: UtcDatetime = field(default_factory=utc_now)


@dataclass(frozen=True)
class Achievement:
    """A catalog achievement (e.g. 'first_book', 'streak_7')."""

    id: str
    key: str
    title: str
    description: str = ""
    icon: str | None = None
    points: int = 100
    created_at: UtcDatetime = field(default_factory=utc_now)


@dataclass(frozen=True)
class UserAchievement:
    """Join record — which achievements a user has earned."""

    user_id: UserId
    achievement_id: str
    earned_at: UtcDatetime = field(default_factory=utc_now)
