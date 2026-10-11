"""Tests for the upload book use case."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from application.use_cases.upload_book_use_case import (
    UploadBookInput,
    UploadBookUseCase,
    _ext_to_mime,
    _sanitize_ext,
)
from domain.entities.book import Book
from shared.errors import AppError
from shared.ids import BookId
from shared.result import Err, Ok
from tests.conftest import DEFAULT_TEST_TENANT

# asyncio mark is applied only to TestUploadBookUseCase via its fixture
# Helper test classes below are synchronous.


@pytest.mark.asyncio
class TestUploadBookUseCase:
    """Tests for UploadBookUseCase."""

    @pytest.fixture
    def use_case(self) -> UploadBookUseCase:
        """Set up an UploadBookUseCase with mocked repos."""
        book_repo = AsyncMock()
        file_storage = AsyncMock()
        quota_port = AsyncMock()
        tenant_repo = AsyncMock()
        return UploadBookUseCase(
            book_repo=book_repo,
            file_storage=file_storage,
            quota_port=quota_port,
            tenant_repo=tenant_repo,
        )

    @pytest.fixture
    def sample_book(self) -> Book:
        """Create a sample book fixture."""
        return Book(tenant_id=DEFAULT_TEST_TENANT, id=BookId(101), title="الخيميائي", author="باولو كويلو")

    async def test_empty_file_uri_rejected(self, use_case: UploadBookUseCase) -> None:
        """Reject an empty file URI."""
        result = await use_case(UploadBookInput(book_id=BookId(101), file_uri="", file_ext="pdf"))
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INVALID_INPUT

    async def test_book_not_found_propagates_error(self, use_case: UploadBookUseCase) -> None:
        """Propagate an error when the book is not found."""
        use_case._book_repo.get_by_id = AsyncMock(  # type: ignore[method-assign]
            return_value=Err(AppError.NOT_FOUND)
        )
        result = await use_case(
            UploadBookInput(book_id=BookId(999), file_uri="https://r2.example/b.epub", file_ext="epub")
        )
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_successful_publish(self, use_case: UploadBookUseCase, sample_book: Book) -> None:
        """Successfully publish a book upload."""
        use_case._book_repo.get_by_id = AsyncMock(return_value=Ok(sample_book))  # type: ignore[method-assign]
        use_case._file_storage.get_file_size = AsyncMock(return_value=Ok(5_242_880))  # type: ignore[method-assign]
        use_case._book_repo.update = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        result = await use_case(
            UploadBookInput(book_id=BookId(101), file_uri="https://r2.example/b.epub", file_ext="epub")
        )
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.file_url == "https://r2.example/b.epub"
        assert output.mime_type == "application/epub+zip"
        assert output.book.file_url == "https://r2.example/b.epub"

    async def test_patched_book_immutability(self, use_case: UploadBookUseCase, sample_book: Book) -> None:
        """Ensure the original book is not mutated by the upload."""
        use_case._book_repo.get_by_id = AsyncMock(return_value=Ok(sample_book))  # type: ignore[method-assign]
        use_case._file_storage.get_file_size = AsyncMock(return_value=Ok(1_048_576))  # type: ignore[method-assign]
        use_case._book_repo.update = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        result = await use_case(
            UploadBookInput(book_id=BookId(101), file_uri="https://r2.example/b.epub", file_ext="pdf")
        )
        output = result.unwrap()
        assert output.book.file_url == "https://r2.example/b.epub"
        assert sample_book.file_url is None

    async def test_file_size_fallback_keeps_existing(self, use_case: UploadBookUseCase, sample_book: Book) -> None:
        """Keep the existing file size when fetching the new size fails."""
        book = Book(tenant_id=DEFAULT_TEST_TENANT, id=BookId(101), title="t", author="a", file_size_mb=5.0)
        use_case._book_repo.get_by_id = AsyncMock(return_value=Ok(book))  # type: ignore[method-assign]
        use_case._file_storage.get_file_size = AsyncMock(  # type: ignore[method-assign]
            return_value=Err(AppError.UNAVAILABLE)
        )
        use_case._book_repo.update = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        result = await use_case(
            UploadBookInput(book_id=BookId(101), file_uri="https://r2.example/b.epub", file_ext="pdf")
        )
        assert isinstance(result, Ok)

    async def test_update_failure_returns_internal(self, use_case: UploadBookUseCase, sample_book: Book) -> None:
        """Return an internal error when updating the book fails."""
        use_case._book_repo.get_by_id = AsyncMock(return_value=Ok(sample_book))  # type: ignore[method-assign]
        use_case._file_storage.get_file_size = AsyncMock(return_value=Ok(1_048_576))  # type: ignore[method-assign]
        use_case._book_repo.update = AsyncMock(  # type: ignore[method-assign]
            return_value=Err(AppError.UNAVAILABLE)
        )
        result = await use_case(
            UploadBookInput(book_id=BookId(101), file_uri="https://r2.example/b.epub", file_ext="pdf")
        )
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INTERNAL


# ═════════════════════════════════════════════════════════════════════════════
# Pure function tests for helper utilities (NOT async)
# ═════════════════════════════════════════════════════════════════════════════


class TestSanitizeExt:
    """Tests for the _sanitize_ext helper."""

    def test_known_extension(self) -> None:
        """Return the extension for known types."""
        assert _sanitize_ext("pdf") == "pdf"
        assert _sanitize_ext(".EPUB") == "epub"

    def test_unknown_falls_back_to_pdf(self) -> None:
        """Fall back to pdf for unknown extensions."""
        assert _sanitize_ext(".txt") == "pdf"
        assert _sanitize_ext("") == "pdf"

    def test_allowed_extensions(self) -> None:
        """Accept all allowed extensions."""
        for ext in ["pdf", "epub", "mobi", "djvu", "fb2"]:
            assert _sanitize_ext(ext) == ext


class TestExtToMime:
    """Tests for the _ext_to_mime helper."""

    def test_known_mime(self) -> None:
        """Return the correct MIME type for known extensions."""
        assert _ext_to_mime("pdf") == "application/pdf"
        assert _ext_to_mime("epub") == "application/epub+zip"

    def test_unknown_mime(self) -> None:
        """Return octet-stream for unknown extensions."""
        assert _ext_to_mime("txt") == "application/octet-stream"
