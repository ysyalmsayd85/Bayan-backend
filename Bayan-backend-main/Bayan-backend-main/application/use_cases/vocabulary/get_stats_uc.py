"""Use Case: Aggregated vocabulary statistics."""

from __future__ import annotations

from dataclasses import dataclass

from application.dto.vocabulary_dto import VocabularyStatsDTO
from application.ports.repositories.vocabulary_repo import VocabularyRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

__all__ = ["GetStatsInput", "GetStatsUseCase"]


@dataclass(frozen=True, slots=True, kw_only=True)
class GetStatsInput:
    user_id: UserId


class GetStatsUseCase:
    def __init__(self, vocab_repo: VocabularyRepo) -> None:
        self._repo = vocab_repo

    async def __call__(self, dto: GetStatsInput) -> Result[VocabularyStatsDTO, AppError]:
        result = await self._repo.get_stats(dto.user_id)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(result.unwrap())
