"""List open content reports use case (Phase 7.3)."""

from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.content_report_repo import ContentReportRepo
from domain.entities.content_report import ContentReport
from shared.errors import AppError
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class ListContentReportsInput:
    limit: int = 50
    offset: int = 0


@dataclass(frozen=True)
class ListContentReportsOutput:
    reports: list[ContentReport]


class ListContentReportsUseCase:
    def __init__(self, content_report_repo: ContentReportRepo) -> None:
        self._repo = content_report_repo

    async def __call__(self, input_dto: ListContentReportsInput) -> Result[ListContentReportsOutput, AppError]:
        result = await self._repo.list_open(limit=input_dto.limit, offset=input_dto.offset)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(ListContentReportsOutput(reports=result.unwrap()))
