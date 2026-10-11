"""Gamification API schemas."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field


class GamificationStateOut(BaseModel):
    current_streak: int = 0
    longest_streak: int = 0
    total_points: int = 0
    last_active_date: date | str | None = None


class AchievementOut(BaseModel):
    key: str
    title: str
    description: str = ""
    icon: str | None = None
    points: int = 100
    earned: bool = False


class GamificationFullOut(BaseModel):
    state: GamificationStateOut
    achievements: list[AchievementOut] = Field(default_factory=list)


class DailyCheckinOut(BaseModel):
    id: str
    checkin_date: date | str
    points_earned: int = 10
    created_at: datetime | str | None = None


class DailyCheckinResponseOut(BaseModel):
    state: GamificationStateOut
    checkin: DailyCheckinOut
    new_achievements: list[str] = Field(default_factory=list)


class CheckinHistoryOut(BaseModel):
    checkins: list[DailyCheckinOut] = Field(default_factory=list)


class DailyCheckinIn(BaseModel):
    checkin_date: date | str | None = None
