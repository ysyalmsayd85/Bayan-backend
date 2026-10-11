"""Use Case: List vocabulary words with filters + aggregate stats."""

from __future__ import annotations

from dataclasses import dataclass, field

from application.dto.vocabulary_dto import VocabularyStatsDTO, VocabularyWordDTO
from application.ports.repositories.vocabulary_repo import VocabularyRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

__all__ = ["ListWordsInput", "ListWordsOutput", "ListWordsUseCase"]


@dataclass(frozen=True, slots=True, kw_only=True)
class ListWordsInput:
    user_id: UserId
    status: str | None = None
    book_id: int | None = None
    language: str | None = None
    search: str | None = None
    sort: str = "updated_at"
    page: int = 1
    limit: int = 20


@dataclass(frozen=True, slots=True, kw_only=True)
class ListWordsOutput:
    words: list[VocabularyWordDTO] = field(default_factory=list)
    total: int = 0
    stats: VocabularyStatsDTO = field(default_factory=VocabularyStatsDTO)


class ListWordsUseCase:
    def __init__(self, vocab_repo: VocabularyRepo) -> None:
        self._repo = vocab_repo

    async def __call__(self, dto: ListWordsInput) -> Result[ListWordsOutput, AppError]:
        result = await self._repo.list_words(
            dto.user_id,
            status=dto.status,
            book_id=dto.book_id,
            language=dto.language,
            search=dto.search,
            sort=dto.sort,
            page=dto.page,
            limit=dto.limit,
        )
        if result.is_err():
            return Err(result.unwrap_err())
        words, total = result.unwrap()

        stats_result = await self._repo.get_stats(dto.user_id)
        if stats_result.is_err():
            return Err(stats_result.unwrap_err())

        return Ok(ListWordsOutput(words=words, total=total, stats=stats_result.unwrap()))
