from __future__ import annotations

from dataclasses import dataclass, field

from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.reader_repo import ReaderRepo
from shared.errors import AppError
from shared.ids import BookId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class ParagraphOut:
    index: int
    text: str
    page: int = 1


@dataclass(frozen=True)
class ChapterOut:
    title: str
    start_index: int = 0


@dataclass(frozen=True)
class GetBookContentInput:
    book_id: int
    from_index: int | None = None
    to_index: int | None = None


@dataclass(frozen=True)
class GetBookContentOutput:
    paragraphs: list[ParagraphOut] = field(default_factory=list)
    total_paragraphs: int = 0
    chapters: list[ChapterOut] = field(default_factory=list)
    range_start: int | None = None
    range_end: int | None = None
    returned_count: int = 0
    has_more: bool = False


class GetBookContentUseCase:
    def __init__(self, reader_repo: ReaderRepo, book_repo: BookRepo) -> None:
        self._reader_repo = reader_repo
        self._book_repo = book_repo

    async def __call__(self, input_dto: GetBookContentInput) -> Result[GetBookContentOutput | None, AppError]:
        book_id = input_dto.book_id
        from_index = input_dto.from_index
        to_index = input_dto.to_index
        if from_index is not None and to_index is not None and from_index > to_index:
            return Err(AppError.INVALID_ARGUMENT)

        book_exists = await self._book_repo.get_by_id(BookId(book_id))
        if book_exists.is_err():
            return Err(AppError.NOT_FOUND)
        if book_exists.unwrap() is None:
            return Err(AppError.NOT_FOUND)

        result = await self._reader_repo.get_book_content(book_id)
        if result.is_err():
            return Err(result.unwrap_err())
        content = result.unwrap()
        if content is None:
            return Ok(None)

        # FP-1.5: optional inclusive range (from_index..to_index) over book-wide
        # paragraph indexes. Boundaries are clamped to the available paragraphs
        # so a `to` beyond the total degrades gracefully instead of erroring.
        total = max(content.total_paragraphs, len(content.paragraphs))
        start = 0 if from_index is None else max(0, from_index)
        end_inclusive = total - 1
        if to_index is not None and to_index < end_inclusive:
            end_inclusive = to_index

        paragraphs = content.paragraphs[start : end_inclusive + 1]

        if from_index is not None or to_index is not None:
            chapters = [
                ChapterOut(title=c.title, start_index=c.start_index)
                for c in content.chapters
                if c.start_index >= start and c.start_index <= end_inclusive
            ]
        else:
            chapters = [ChapterOut(title=c.title, start_index=c.start_index) for c in content.chapters]

        returned_count = len(paragraphs)
        range_start = start if returned_count > 0 else None
        range_end = (start + returned_count - 1) if returned_count > 0 else None
        has_more = bool(range_end is not None and range_end < (total - 1))

        return Ok(
            GetBookContentOutput(
                paragraphs=[ParagraphOut(index=p.index, text=p.text, page=p.page) for p in paragraphs],
                total_paragraphs=total,
                chapters=[ChapterOut(title=c.title, start_index=c.start_index) for c in chapters],
                range_start=range_start,
                range_end=range_end,
                returned_count=returned_count,
                has_more=has_more,
            )
        )
