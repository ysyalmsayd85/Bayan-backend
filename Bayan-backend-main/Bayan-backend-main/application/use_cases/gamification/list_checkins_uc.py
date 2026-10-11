"""List user check-in history use case."""

from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.gamification_repo import GamificationRepo
from domain.entities.gamification import DailyCheckin
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class ListCheckinsInput:
    user_id: UserId
    limit: int = 30
    offset: int = 0


@dataclass(frozen=True)
class ListCheckinsOutput:
    checkins: list[DailyCheckin]


class ListCheckinsUseCase:
    def __init__(self, gamification_repo: GamificationRepo) -> None:
        self._repo = gamification_repo

    async def __call__(
        self,
        input_dto: ListCheckinsInput,
    ) -> Result[ListCheckinsOutput, AppError]:
        result = await self._repo.list_checkins(
            input_dto.user_id,
            limit=input_dto.limit,
            offset=input_dto.offset,
        )
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(ListCheckinsOutput(checkins=result.unwrap()))
