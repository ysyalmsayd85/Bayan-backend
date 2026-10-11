"""Resolve content report use case — admin moderation (Phase 7.3)."""

from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.content_report_repo import ContentReportRepo
from domain.entities.content_report import ContentReport
from shared.errors import AppError
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class ResolveContentReportInput:
    report_id: str
    resolved_by: str
    action: str = "resolved"
    note: str = ""


@dataclass(frozen=True)
class ResolveContentReportOutput:
    report: ContentReport


class ResolveContentReportUseCase:
    def __init__(self, content_report_repo: ContentReportRepo) -> None:
        self._repo = content_report_repo

    async def __call__(self, input_dto: ResolveContentReportInput) -> Result[ResolveContentReportOutput, AppError]:
        result = await self._repo.get_by_id(input_dto.report_id)
        if result.is_err():
            return Err(result.unwrap_err())

        report = result.unwrap()
        if report.status != "open":
            return Err(AppError.CONFLICT)

        if input_dto.action == "taken_down":
            updated = report.takedown(resolved_by=input_dto.resolved_by, note=input_dto.note)
        elif input_dto.action == "dismissed":
            updated = report.dismiss(resolved_by=input_dto.resolved_by, note=input_dto.note)
        else:
            updated = report.resolve(resolved_by=input_dto.resolved_by, note=input_dto.note)

        update_result = await self._repo.update(updated)
        if update_result.is_err():
            return Err(update_result.unwrap_err())
        return Ok(ResolveContentReportOutput(report=update_result.unwrap()))
