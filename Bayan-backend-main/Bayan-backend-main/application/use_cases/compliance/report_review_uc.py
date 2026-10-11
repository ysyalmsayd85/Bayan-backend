"""Report review use case (Phase 1.2)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from application.ports.repositories.content_report_repo import ContentReportRepo
from application.ports.repositories.review_repo import ReviewRepo
from domain.entities.content_report import ContentReport
from shared.errors import AppError
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class ReportReviewInput:
    review_id: str
    reporter_id: str | None = None
    reason: str = ""
    description: str = ""


@dataclass(frozen=True)
class ReportReviewOutput:
    report: ContentReport


class ReportReviewUseCase:
    def __init__(
        self,
        content_report_repo: ContentReportRepo,
        review_repo: ReviewRepo,
    ) -> None:
        self._content_report_repo = content_report_repo
        self._review_repo = review_repo

    async def __call__(self, input_dto: ReportReviewInput) -> Result[ReportReviewOutput, AppError]:
        if not input_dto.reason:
            return Err(AppError.INVALID_INPUT)

        review_result = await self._review_repo.get_review(input_dto.review_id)
        if review_result.is_err():
            return Err(review_result.unwrap_err())
        # F-001 (5.6.6): a report is only allowed when the review row exists —
        # Ok(None) must be treated the same as a missing review.
        if review_result.unwrap() is None:
            return Err(AppError.NOT_FOUND)

        report = ContentReport(
            id=uuid.uuid4().hex,
            reporter_id=input_dto.reporter_id,
            reason=input_dto.reason,
            description=input_dto.description,
            target_type="review",
            target_id=input_dto.review_id,
        )
        result = await self._content_report_repo.create(report)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(ReportReviewOutput(report=result.unwrap()))
