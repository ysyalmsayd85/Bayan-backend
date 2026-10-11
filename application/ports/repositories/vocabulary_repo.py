from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from application.dto.vocabulary_dto import (
    SrsAnswer,
    VocabularyStatsDTO,
    VocabularyWordDTO,
)
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result

__all__ = ["VocabularyRepo"]


@runtime_checkable
class VocabularyRepo(Protocol):
    async def create_word(self, word: VocabularyWordDTO) -> Result[VocabularyWordDTO, AppError]: ...

    async def get_word(
        self,
        user_id: UserId,
        word_id: str,
    ) -> Result[VocabularyWordDTO | None, AppError]: ...

    async def find_word(
        self,
        user_id: UserId,
        word: str,
        source_language: str,
    ) -> Result[VocabularyWordDTO | None, AppError]: ...

    async def list_words(
        self,
        user_id: UserId,
        *,
        status: str | None = None,
        book_id: int | None = None,
        language: str | None = None,
        search: str | None = None,
        sort: str = "updated_at",
        page: int = 1,
        limit: int = 20,
    ) -> Result[tuple[list[VocabularyWordDTO], int], AppError]: ...

    async def update_word(
        self,
        user_id: UserId,
        word_id: str,
        fields: dict,
    ) -> Result[VocabularyWordDTO | None, AppError]: ...

    async def delete_word(self, user_id: UserId, word_id: str) -> Result[int, AppError]: ...

    async def get_stats(self, user_id: UserId) -> Result[VocabularyStatsDTO, AppError]: ...

    async def get_due_words(
        self,
        user_id: UserId,
        limit: int = 20,
    ) -> Result[list[VocabularyWordDTO], AppError]: ...

    async def add_review(
        self,
        user_id: UserId,
        word_id: str,
        quality: SrsAnswer,
        reviewed_at: datetime | None,
    ) -> Result[None, AppError]: ...

    async def import_words(
        self,
        user_id: UserId,
        words: list[VocabularyWordDTO],
    ) -> Result[int, AppError]: ...
