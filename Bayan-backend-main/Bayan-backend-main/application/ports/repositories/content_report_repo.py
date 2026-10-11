"""Content report repository port."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.content_report import ContentReport
from shared.errors import AppError
from shared.result import Result


@runtime_checkable
class ContentReportRepo(Protocol):
    async def create(self, report: ContentReport) -> Result[ContentReport, AppError]: ...

    async def get_by_id(self, report_id: str) -> Result[ContentReport, AppError]: ...

    async def list_open(self, *, limit: int = 50, offset: int = 0) -> Result[list[ContentReport], AppError]: ...

    async def update(self, report: ContentReport) -> Result[ContentReport, AppError]: ...

    async def count_by_book(self, book_id: int) -> Result[int, AppError]: ...

    async def list_by_reporter(
        self, reporter_id: str, *, limit: int = 50, offset: int = 0
    ) -> Result[list[ContentReport], AppError]: ...
