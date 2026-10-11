"""Gamification API router."""

from __future__ import annotations

import logging
from datetime import date

from fastapi import APIRouter, Depends

from application.use_cases.gamification.daily_checkin_uc import (
    DailyCheckinInput,
    DailyCheckinUseCase,
)
from application.use_cases.gamification.get_gamification_state_uc import (
    GetGamificationStateInput,
    GetGamificationStateUseCase,
)
from application.use_cases.gamification.list_checkins_uc import (
    ListCheckinsInput,
    ListCheckinsUseCase,
)
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import (
    get_daily_checkin_uc,
    get_gamification_state_uc,
    get_list_checkins_uc,
    http_error,
)
from presentation.api.schemas.gamification_schema import (
    AchievementOut,
    CheckinHistoryOut,
    DailyCheckinOut,
    DailyCheckinResponseOut,
    GamificationFullOut,
    GamificationStateOut,
)
from shared.ids import UserId
from shared.pagination import clamp_limit, clamp_offset

logger = logging.getLogger("bayan.api.gamification")

router = APIRouter(prefix="/users/me/gamification", tags=["gamification"])


@router.get("", response_model=GamificationFullOut)
async def get_gamification_state(
    current_user: UserId = Depends(get_current_user),
    uc: GetGamificationStateUseCase = Depends(get_gamification_state_uc),
) -> GamificationFullOut:
    result = await uc(GetGamificationStateInput(user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    earned_keys = set(output.earned_achievement_keys)
    return GamificationFullOut(
        state=GamificationStateOut(
            current_streak=output.state.current_streak,
            longest_streak=output.state.longest_streak,
            total_points=output.state.total_points,
            last_active_date=output.state.last_active_date,
        ),
        achievements=[
            AchievementOut(
                key=a.key,
                title=a.title,
                description=a.description,
                icon=a.icon,
                points=a.points,
                earned=a.key in earned_keys,
            )
            for a in output.achievements
        ],
    )


@router.post("/checkin", response_model=DailyCheckinResponseOut, status_code=201)
async def daily_checkin(
    current_user: UserId = Depends(get_current_user),
    uc: DailyCheckinUseCase = Depends(get_daily_checkin_uc),
) -> DailyCheckinResponseOut:
    checkin_date = date.today()
    result = await uc(DailyCheckinInput(user_id=current_user, checkin_date=checkin_date))
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return DailyCheckinResponseOut(
        state=GamificationStateOut(
            current_streak=output.state.current_streak,
            longest_streak=output.state.longest_streak,
            total_points=output.state.total_points,
            last_active_date=output.state.last_active_date,
        ),
        checkin=DailyCheckinOut(
            id=output.checkin.id,
            checkin_date=output.checkin.checkin_date,
            points_earned=output.checkin.points_earned,
            created_at=output.checkin.created_at,
        ),
        new_achievements=output.new_achievements,
    )


@router.get("/checkins", response_model=CheckinHistoryOut)
async def list_checkins(
    limit: int = 30,
    offset: int = 0,
    current_user: UserId = Depends(get_current_user),
    uc: ListCheckinsUseCase = Depends(get_list_checkins_uc),
) -> CheckinHistoryOut:
    result = await uc(
        ListCheckinsInput(
            user_id=current_user,
            limit=clamp_limit(limit),
            offset=clamp_offset(offset),
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return CheckinHistoryOut(
        checkins=[
            DailyCheckinOut(
                id=c.id,
                checkin_date=c.checkin_date,
                points_earned=c.points_earned,
                created_at=c.created_at,
            )
            for c in output.checkins
        ],
    )
