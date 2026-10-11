"""Tests for the B-8 non-PDF (EPUB) content extraction job."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from domain.entities.book_content import Chapter
from infrastructure.jobs import content_extraction_job as job
from shared.result import Err, Ok


class TestExtractTextFromEpub:
    """B-8: the EPUB track must detect chapter headings like the PDF track."""

    @patch("fitz.open")
    def test_detects_chapter_headings(self, mock_open: MagicMock, tmp_path: Path) -> None:
        page1 = MagicMock()
        page1.get_text.return_value = (
            "Chapter One\nThis is a longer paragraph with plenty of text to keep it long.\nMore text continues."
        )
        page2 = MagicMock()
        page2.get_text.return_value = "Chapter Two\nA second paragraph of sufficient length to be recorded here."
        doc = MagicMock()
        doc.__len__.return_value = 2
        doc.load_page.side_effect = [page1, page2]
        mock_open.return_value = doc

        paragraphs, chapters = job._extract_text_from_epub(str(tmp_path / "fake.epub"))

        assert chapters
        assert chapters[0].title == "Chapter One"
        assert isinstance(chapters[0], Chapter)
        # Chapter headings are not also recorded as body paragraphs.
        assert not any(p.startswith("Chapter") for p in paragraphs)

    @patch("fitz.open")
    def test_paragraphs_accumulate(self, mock_open: MagicMock, tmp_path: Path) -> None:
        page = MagicMock()
        page.get_text.return_value = (
            "First sentence here continues into a body paragraph of adequate length.\n"
            "\n"
            "Second paragraph and it is definitely long enough to be kept."
        )
        doc = MagicMock()
        doc.__len__.return_value = 1
        doc.load_page.return_value = page
        mock_open.return_value = doc

        paragraphs, chapters = job._extract_text_from_epub(str(tmp_path / "fake.epub"))
        assert len(paragraphs) == 2
        assert not chapters


class TestExtractContentExtension:
    """B-8: extension detection must handle query strings and skip unsupported."""

    async def test_epub_url_with_query_is_detected(self) -> None:
        file_storage = AsyncMock()
        file_storage.download_to_path.return_value = Ok(None)
        reader_repo = AsyncMock()
        reader_repo.upsert_book_content.return_value = Ok(None)

        with patch.object(
            job,
            "_extract_text_from_epub",
            return_value=(["Some long body paragraph that qualifies."], []),
        ):
            ok = await job._extract_content(
                "1",
                "https://cdn.example.com/book.epub?token=abc",
                file_storage,
                reader_repo,
            )
        assert ok is True
        assert file_storage.download_to_path.await_count == 1

    async def test_unsupported_extension_skipped(self) -> None:
        file_storage = AsyncMock()
        reader_repo = AsyncMock()

        ok = await job._extract_content(
            "1",
            "https://cdn.example.com/book.mobi",
            file_storage,
            reader_repo,
        )
        assert ok is False
        file_storage.download_to_path.assert_not_called()

    async def test_pdf_falls_through_to_pdf_extractor(self) -> None:
        file_storage = AsyncMock()
        file_storage.download_to_path.return_value = Ok(None)
        reader_repo = AsyncMock()
        reader_repo.upsert_book_content.return_value = Ok(None)

        with patch.object(
            job,
            "_extract_text_from_pdf",
            return_value=(["Some long body paragraph that qualifies."], []),
        ):
            ok = await job._extract_content(
                "1",
                "https://cdn.example.com/book.PDF",
                file_storage,
                reader_repo,
            )
        assert ok is True

    async def test_download_failure_returns_false(self) -> None:
        file_storage = AsyncMock()
        file_storage.download_to_path.return_value = Err(...)
        reader_repo = AsyncMock()

        ok = await job._extract_content(
            "1",
            "https://cdn.example.com/book.epub",
            file_storage,
            reader_repo,
        )
        assert ok is False
