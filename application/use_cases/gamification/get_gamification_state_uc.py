"""Get user gamification state use case."""

from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.gamification_repo import GamificationRepo
from domain.entities.gamification import Achievement, UserGamification
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class GetGamificationStateInput:
    user_id: UserId


@dataclass(frozen=True)
class GetGamificationStateOutput:
    state: UserGamification
    achievements: list[Achievement]
    earned_achievement_keys: list[str]


class GetGamificationStateUseCase:
    def __init__(self, gamification_repo: GamificationRepo) -> None:
        self._repo = gamification_repo

    async def __call__(
        self,
        input_dto: GetGamificationStateInput,
    ) -> Result[GetGamificationStateOutput, AppError]:
        state_result = await self._repo.get_user_state(input_dto.user_id)
        if state_result.is_err():
            return Err(state_result.unwrap_err())

        achievements_result = await self._repo.list_all_achievements()
        if achievements_result.is_err():
            return Err(achievements_result.unwrap_err())

        earned_result = await self._repo.list_user_achievements(input_dto.user_id)
        if earned_result.is_err():
            return Err(earned_result.unwrap_err())

        earned_map_result = await self._repo.list_user_achievements(input_dto.user_id)
        earned_keys: list[str] = []
        if earned_map_result.is_ok():
            earned_ids = {ua.achievement_id for ua in earned_map_result.unwrap()}
            all_achievements = achievements_result.unwrap()
            earned_keys = [a.key for a in all_achievements if a.id in earned_ids]

        return Ok(
            GetGamificationStateOutput(
                state=state_result.unwrap(),
                achievements=achievements_result.unwrap(),
                earned_achievement_keys=earned_keys,
            )
        )
