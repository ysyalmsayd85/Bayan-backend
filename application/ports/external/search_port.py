"""application/ports/external/search_port.py — Search abstraction port.

Defines the protocol for pluggable search backends (PostgreSQL FTS,
Elasticsearch, etc.).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SearchResult:
    book_id: int
    score: float
    title: str
    author: str


class SearchPort(Protocol):
    """Pluggable search backend protocol."""

    async def search(
        self,
        query: str,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> list[SearchResult]:
        """Return ranked search results for *query*."""
        ...

    async def index_book(self, book_id: int, title: str, author: str, tags: str) -> None:
        """Index or update a single book in the search backend."""
        ...

    async def remove_book(self, book_id: int) -> None:
        """Remove a book from the search index."""
        ...
