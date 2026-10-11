"""List user's own content reports use case (Phase 1.3)."""

from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.content_report_repo import ContentReportRepo
from domain.entities.content_report import ContentReport
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class ListMyReportsInput:
    user_id: UserId
    limit: int = 50
    offset: int = 0


@dataclass(frozen=True)
class ListMyReportsOutput:
    reports: list[ContentReport]


class ListMyReportsUseCase:
    def __init__(self, content_report_repo: ContentReportRepo) -> None:
        self._repo = content_report_repo

    async def __call__(self, input_dto: ListMyReportsInput) -> Result[ListMyReportsOutput, AppError]:
        result = await self._repo.list_by_reporter(
            str(input_dto.user_id),
            limit=input_dto.limit,
            offset=input_dto.offset,
        )
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(ListMyReportsOutput(reports=result.unwrap()))
