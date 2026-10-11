"""Tests for presentation/handlers/callbacks.py."""

from __future__ import annotations

from presentation.telegram.handlers.callbacks import (
    REQUEST_BOOK_QUERY_MAX_LEN,
    BookActionCallback,
    CategoryActionCallback,
    NavigationCallback,
    RequestBookCallback,
    SearchPageCallback,
    make_request_book_callback,
)


class TestCallbackData:
    def test_book_action_callback(self) -> None:
        cb = BookActionCallback(action="download", book_id=42)
        assert cb.action == "download"
        assert cb.book_id == 42

    def test_category_action_callback(self) -> None:
        cb = CategoryActionCallback(action="browse", cat_id=5)
        assert cb.action == "browse"
        assert cb.cat_id == 5

    def test_navigation_callback(self) -> None:
        cb = NavigationCallback(destination="main_menu")
        assert cb.destination == "main_menu"

    def test_search_page_callback(self) -> None:
        cb = SearchPageCallback(query_hash="abcd1234", page=2)
        assert cb.query_hash == "abcd1234"
        assert cb.page == 2

    def test_request_book_callback(self) -> None:
        cb = RequestBookCallback(query="test book")
        assert cb.query == "test book"

    def test_make_request_book_callback_short(self) -> None:
        cb = make_request_book_callback("hello")
        assert cb.query == "hello"

    def test_make_request_book_callback_truncated(self) -> None:
        long_query = "a" * (REQUEST_BOOK_QUERY_MAX_LEN + 10)
        cb = make_request_book_callback(long_query)
        assert len(cb.query) == REQUEST_BOOK_QUERY_MAX_LEN
        assert cb.query == "a" * REQUEST_BOOK_QUERY_MAX_LEN

    def test_make_request_book_callback_empty(self) -> None:
        cb = make_request_book_callback("")
        assert cb.query == ""
