"""Tests for presentation/cards/book_card.py — book info card builder."""

from __future__ import annotations

from datetime import datetime

from domain.entities.book import Book
from presentation.cards.book_card import _truncate, build_book_card
from shared.ids import mk_book_id
from tests.conftest import DEFAULT_TEST_TENANT


class TestTruncate:
    """Tests for _truncate helper."""

    def test_none_returns_empty(self) -> None:
        assert _truncate(None) == ""

    def test_empty_returns_empty(self) -> None:
        assert _truncate("") == ""

    def test_short_text_unchanged(self) -> None:
        assert _truncate("hello") == "hello"

    def test_long_text_truncated(self) -> None:
        text = "a" * 500
        result = _truncate(text, limit=10)
        assert len(result) == 11  # 10 chars + "…"
        assert result.endswith("…")

    def test_exact_limit_not_truncated(self) -> None:
        text = "a" * 10
        result = _truncate(text, limit=10)
        assert result == text


class TestBuildBookCard:
    """Tests for build_book_card."""

    def _make_book(
        self,
        file_url: str | None = "https://example.com/book.pdf",
        category_id: int | None = 5,
        description: str = "A great book",
        pub_year: int | None = None,
    ) -> Book:
        return Book(
            tenant_id=DEFAULT_TEST_TENANT,
            id=mk_book_id(1),
            title="Test Book",
            author="Test Author",
            description=description,
            category_id=category_id,
            file_url=file_url,
            pub_year=pub_year,
            added_at=datetime(2024, 1, 1),
        )

    def test_basic_card(self) -> None:
        book = self._make_book()
        caption, keyboard = build_book_card(book)
        assert "Test Book" in caption
        assert "Test Author" in caption
        assert keyboard is not None

    def test_card_with_header(self) -> None:
        book = self._make_book()
        caption, _ = build_book_card(book, header="🎉 New book!")
        assert "🎉 New book!" in caption

    def test_card_with_category_name(self) -> None:
        book = self._make_book()
        caption, _ = build_book_card(book, category_name="علوم")
        assert "علوم" in caption

    def test_card_no_download_button(self) -> None:
        book = self._make_book()
        caption, keyboard = build_book_card(book, include_download=False)
        assert "Test Book" in caption
        assert keyboard is not None  # category button still visible

    def test_card_no_file_still_has_category_button(self) -> None:
        book = self._make_book(file_url=None)
        _, keyboard = build_book_card(book)
        assert keyboard is not None

    def test_card_no_category(self) -> None:
        book = self._make_book(category_id=None)
        _, keyboard = build_book_card(book)
        assert keyboard is not None  # download button still present

    def test_card_pub_year(self) -> None:
        book = self._make_book(pub_year=2024)
        caption, _ = build_book_card(book)
        assert "2024" in caption

    def test_card_long_description_truncated(self) -> None:
        book = self._make_book(description="x" * 500)
        caption, _ = build_book_card(book)
        assert len(caption) < 600
