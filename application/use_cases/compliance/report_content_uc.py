"""Report content use case (Phase 7.3)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from application.ports.repositories.content_report_repo import ContentReportRepo
from domain.entities.content_report import ContentReport
from shared.errors import AppError
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class ReportContentInput:
    book_id: int
    reporter_id: str | None = None
    reason: str = ""
    description: str = ""


@dataclass(frozen=True)
class ReportContentOutput:
    report: ContentReport


class ReportContentUseCase:
    def __init__(self, content_report_repo: ContentReportRepo) -> None:
        self._repo = content_report_repo

    async def __call__(self, input_dto: ReportContentInput) -> Result[ReportContentOutput, AppError]:
        if not input_dto.reason:
            return Err(AppError.INVALID_INPUT)

        report = ContentReport(
            id=uuid.uuid4().hex,
            book_id=input_dto.book_id,
            reporter_id=input_dto.reporter_id,
            reason=input_dto.reason,
            description=input_dto.description,
        )
        result = await self._repo.create(report)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(ReportContentOutput(report=result.unwrap()))
