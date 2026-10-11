from __future__ import annotations

from dataclasses import dataclass, field

from shared.time_utils import UtcDatetime


@dataclass(frozen=True)
class Paragraph:
    index: int
    text: str
    page: int = 1


@dataclass(frozen=True)
class Chapter:
    title: str
    start_index: int = 0


@dataclass(frozen=True)
class BookContent:
    book_id: str
    paragraphs: list[Paragraph] = field(default_factory=list)
    total_paragraphs: int = 0
    chapters: list[Chapter] = field(default_factory=list)
    extracted_at: UtcDatetime | None = None
