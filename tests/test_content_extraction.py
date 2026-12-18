"""Tests for the content extraction job."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from domain.entities.book_content import Chapter
from infrastructure.jobs import content_extraction_job as job
from shared.result import Err, Ok


class TestExtractTextFromEpub:
    """B-8: the EPUB track must detect chapter headings like the PDF track."""

    def test_detects_chapter_headings(self, tmp_path: Path) -> None:
        page1 = MagicMock()
        page1.get_text.return_value = (
            "Chapter One\nThis is a longer paragraph with plenty of text to keep it long.\nMore text continues."
        )
        page2 = MagicMock()
        page2.get_text.return_value = "Chapter Two\nA second paragraph of sufficient length to be recorded here."
        doc = MagicMock()
        doc.__len__.return_value = 2
        doc.load_page.side_effect = [page1, page2]
        fake_fitz = MagicMock()
        fake_fitz.open.return_value = doc

        with patch.object(job, "_load_fitz", return_value=fake_fitz):
            paragraphs, chapters = job._extract_text_from_epub(str(tmp_path / "fake.epub"))

        assert chapters
        assert chapters[0].title == "Chapter One"
        assert isinstance(chapters[0], Chapter)
        # Chapter headings are not also recorded as body paragraphs.
        assert not any(p.text.startswith("Chapter") for p in paragraphs)
        # EPUB uses deterministic synthetic pages (paragraph-order based)
        assert all(p.page >= 1 for p in paragraphs)

    def test_paragraphs_accumulate(self, tmp_path: Path) -> None:
        page = MagicMock()
        page.get_text.return_value = (
            "First sentence here continues into a body paragraph of adequate length.\n"
            "\n"
            "Second paragraph and it is definitely long enough to be kept."
        )
        doc = MagicMock()
        doc.__len__.return_value = 1
        doc.load_page.return_value = page
        fake_fitz = MagicMock()
        fake_fitz.open.return_value = doc

        with patch.object(job, "_load_fitz", return_value=fake_fitz):
            paragraphs, chapters = job._extract_text_from_epub(str(tmp_path / "fake.epub"))
        assert len(paragraphs) == 2
        assert [p.text for p in paragraphs] == [
            "First sentence here continues into a body paragraph of adequate length.",
            "Second paragraph and it is definitely long enough to be kept.",
        ]
        assert not chapters


class TestExtractTextFromPdf:
    """PDF extraction must preserve actual source page numbers (1-based)."""

    def test_preserves_actual_pdf_page_numbers(self, tmp_path: Path) -> None:
        page1 = MagicMock()
        page1.get_text.return_value = "This is a sufficiently long paragraph on the first PDF page."
        page2 = MagicMock()
        page2.get_text.return_value = ""  # blank page should be skipped without shifting pages
        page3 = MagicMock()
        page3.get_text.return_value = "This paragraph lives on the third PDF page and should keep that page."
        doc = MagicMock()
        doc.__len__.return_value = 3
        doc.load_page.side_effect = [page1, page2, page3]
        fake_fitz = MagicMock()
        fake_fitz.open.return_value = doc

        with patch.object(job, "_load_fitz", return_value=fake_fitz):
            paragraphs, chapters = job._extract_text_from_pdf(str(tmp_path / "fake.pdf"))

        assert [p.page for p in paragraphs] == [1, 3]
        assert [p.index for p in paragraphs] == [0, 1]
        assert paragraphs[0].text.startswith("This is a sufficiently long paragraph")
        assert paragraphs[1].text.startswith("This paragraph lives on the third")
        assert chapters == []

    def test_chapter_heading_uses_source_page(self, tmp_path: Path) -> None:
        page1 = MagicMock()
        page1.get_text.return_value = ""
        page2 = MagicMock()
        page2.get_text.return_value = "Chapter Two\nBody text that is definitely long enough to become a paragraph."
        doc = MagicMock()
        doc.__len__.return_value = 2
        doc.load_page.side_effect = [page1, page2]
        fake_fitz = MagicMock()
        fake_fitz.open.return_value = doc

        with patch.object(job, "_load_fitz", return_value=fake_fitz):
            paragraphs, chapters = job._extract_text_from_pdf(str(tmp_path / "fake.pdf"))

        assert chapters == [Chapter(title="Chapter Two", start_index=0)]
        assert len(paragraphs) == 1
        assert paragraphs[0].page == 2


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
            return_value=([job.Paragraph(index=0, text="Some long body paragraph that qualifies.", page=1)], []),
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
            return_value=([job.Paragraph(index=0, text="Some long body paragraph that qualifies.", page=1)], []),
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


class TestFindBooksNeedingExtraction:
    @staticmethod
    def _patch_session_factory(monkeypatch: pytest.MonkeyPatch, session: AsyncMock):
        import sys
        import types

        cm = AsyncMock()
        cm.__aenter__.return_value = session
        cm.__aexit__.return_value = None
        factory = MagicMock(return_value=cm)

        fake_engine = types.ModuleType("infrastructure.database.engine")
        fake_engine.get_async_session_factory = lambda: factory
        fake_db_pkg = types.ModuleType("infrastructure.database")
        real_db = sys.modules.get("infrastructure.database")
        if real_db is not None:
            fake_db_pkg.__path__ = getattr(real_db, "__path__", [])
        monkeypatch.setitem(sys.modules, "infrastructure.database.engine", fake_engine)
        if real_db is None:
            monkeypatch.setitem(sys.modules, "infrastructure.database", fake_db_pkg)

        fake_sa = types.ModuleType("sqlalchemy")
        fake_sa.text = lambda sql: sql
        monkeypatch.setitem(sys.modules, "sqlalchemy", fake_sa)
        return factory

    async def test_returns_empty_list_when_no_rows(self, monkeypatch: pytest.MonkeyPatch) -> None:
        session = AsyncMock()
        result = MagicMock()
        result.__iter__.return_value = iter([])
        session.execute.return_value = result
        self._patch_session_factory(monkeypatch, session)

        rows = await job._find_books_needing_extraction(object(), 10)

        assert rows == []

    async def test_returns_expected_ids_and_urls(self, monkeypatch: pytest.MonkeyPatch) -> None:
        session = AsyncMock()
        row = MagicMock()
        row.id = 7
        row.file_url = "https://example.com/book.pdf"
        result = MagicMock()
        result.__iter__.return_value = iter([row])
        session.execute.return_value = result
        self._patch_session_factory(monkeypatch, session)

        rows = await job._find_books_needing_extraction(object(), 5)

        assert rows == [("7", "https://example.com/book.pdf")]

    async def test_database_exception_propagates(self, monkeypatch: pytest.MonkeyPatch) -> None:
        session = AsyncMock()
        session.execute.side_effect = RuntimeError("db down")
        self._patch_session_factory(monkeypatch, session)

        with pytest.raises(RuntimeError, match="db down"):
            await job._find_books_needing_extraction(object(), 5)


class TestLazyFitzImport:
    def test_importing_job_module_does_not_import_fitz(self) -> None:
        script = (
            "import json,subprocess,sys\n"
            'code = r"""\n'
            "import sys\n"
            "import importlib\n"
            "sys.modules.pop('infrastructure.jobs.content_extraction_job', None)\n"
            "sys.modules.pop('fitz', None)\n"
            "import infrastructure.jobs.content_extraction_job as job\n"
            "print('fitz' in sys.modules)\n"
            '"""\n'
            "p = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)\n"
            "print(p.stdout)\n"
            "print(p.stderr)\n"
            "sys.exit(p.returncode)\n"
        )
        proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        # The inner script prints True/False for fitz presence.
        assert "False" in proc.stdout
