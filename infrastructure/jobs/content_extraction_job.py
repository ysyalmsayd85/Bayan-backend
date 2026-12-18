"""Background job: Extract text content from book files for the reader.

Downloads book files from R2, extracts paragraphs using PyMuPDF,
and stores them in the book_contents table via ReaderRepo.

Runs as a continuous loop in the worker daemon, polling for books
that have a file_url but no book_contents row.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import logging
import os
import tempfile
from typing import Any

from application.ports.external.file_storage_port import FileStoragePort
from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.reader_repo import ReaderRepo
from domain.entities.book_content import BookContent, Chapter, Paragraph
from shared.result import Err
from shared.time_utils import utc_now

logger = logging.getLogger("bayan.worker.content_extraction")

_IDLE_SLEEP: float = float(os.environ.get("CONTENT_EXTRACTION_IDLE_SECONDS", "30"))
_BATCH_SIZE: int = int(os.environ.get("CONTENT_EXTRACTION_BATCH_SIZE", "5"))

# Paragraph settings
_PARAGRAPHS_PER_PAGE: int = 5
_MIN_PARAGRAPH_LENGTH: int = 10

# L-35: only clear the error streak after this many consecutive successes,
# so a single clean run does not mask an episode of failures.
_ERROR_RESET_AFTER_SUCCESSES: int = 5


def _load_fitz() -> Any:
    """Import PyMuPDF lazily so importing this module does not require it."""
    try:
        return importlib.import_module("fitz")
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "PyMuPDF (package 'pymupdf', module 'fitz') is required for book content extraction"
        ) from exc


def _extract_text_from_pdf(file_path: str) -> tuple[list[Paragraph], list[Chapter]]:
    """Extract paragraphs and chapters from a PDF file using PyMuPDF.

    Page numbers are the actual 1-based PDF source page numbers (page_num + 1),
    not synthetic estimates. This preserves reader progress/bookmark semantics
    that reference real PDF pages.
    """
    paragraphs: list[Paragraph] = []
    chapters: list[Chapter] = []
    fitz = _load_fitz()

    try:
        doc = fitz.open(file_path)
        for page_num in range(len(doc)):
            page = doc.load_page(page_num)
            text = page.get_text("text")
            if not text or not text.strip():
                continue

            source_page = page_num + 1
            # Split page text into paragraphs
            lines = text.split("\n")
            current_paragraph = ""

            for line in lines:
                line = line.strip()
                if not line:
                    if current_paragraph and len(current_paragraph) >= _MIN_PARAGRAPH_LENGTH:
                        paragraphs.append(Paragraph(index=len(paragraphs), text=current_paragraph, page=source_page))
                        current_paragraph = ""
                    continue

                # Detect chapter headings (heuristic: short lines that look like titles)
                if (
                    len(line) < 80
                    and not line.endswith(".")
                    and not line.endswith("،")
                    and len(current_paragraph) == 0
                    and any(c.isalpha() for c in line)
                ):
                    if current_paragraph and len(current_paragraph) >= _MIN_PARAGRAPH_LENGTH:
                        paragraphs.append(Paragraph(index=len(paragraphs), text=current_paragraph, page=source_page))
                    chapters.append(
                        Chapter(
                            title=line,
                            start_index=len(paragraphs),
                        )
                    )
                    current_paragraph = ""
                    continue

                if current_paragraph:
                    current_paragraph += " " + line
                else:
                    current_paragraph = line

            # Flush remaining paragraph
            if current_paragraph and len(current_paragraph) >= _MIN_PARAGRAPH_LENGTH:
                paragraphs.append(Paragraph(index=len(paragraphs), text=current_paragraph, page=source_page))

        doc.close()
    except Exception as exc:
        logger.warning("[ContentExtraction] PDF extraction failed for %s: %s", file_path, exc)

    return paragraphs, chapters


def _extract_text_from_epub(file_path: str) -> tuple[list[Paragraph], list[Chapter]]:
    """Extract paragraphs and chapters from an EPUB file using PyMuPDF.

    B-8: The EPUB track previously produced text but no chapter structure.
    It now runs the same chapter-heading heuristic as the PDF track so the
    reader can present a table of contents for EPUB books too.

    EPUBs do not expose stable print/PDF page numbers, so we assign a
    deterministic synthetic page (index-based) to keep anchors/progress usable.
    """
    paragraphs: list[Paragraph] = []
    chapters: list[Chapter] = []
    fitz = _load_fitz()

    try:
        doc = fitz.open(file_path)
        for page_num in range(len(doc)):
            page = doc.load_page(page_num)
            text = page.get_text("text")
            if not text or not text.strip():
                continue

            lines = text.split("\n")
            current_paragraph = ""

            for line in lines:
                line = line.strip()
                if not line:
                    if current_paragraph and len(current_paragraph) >= _MIN_PARAGRAPH_LENGTH:
                        paragraphs.append(
                            Paragraph(
                                index=len(paragraphs),
                                text=current_paragraph,
                                page=(len(paragraphs) // _PARAGRAPHS_PER_PAGE) + 1,
                            )
                        )
                        current_paragraph = ""
                    continue

                # Detect chapter headings (heuristic: short lines that look like titles)
                if (
                    len(line) < 80
                    and not line.endswith(".")
                    and not line.endswith("،")
                    and len(current_paragraph) == 0
                    and any(c.isalpha() for c in line)
                ):
                    if current_paragraph and len(current_paragraph) >= _MIN_PARAGRAPH_LENGTH:
                        paragraphs.append(
                            Paragraph(
                                index=len(paragraphs),
                                text=current_paragraph,
                                page=(len(paragraphs) // _PARAGRAPHS_PER_PAGE) + 1,
                            )
                        )
                    chapters.append(
                        Chapter(
                            title=line,
                            start_index=len(paragraphs),
                        )
                    )
                    current_paragraph = ""
                    continue

                if current_paragraph:
                    current_paragraph += " " + line
                else:
                    current_paragraph = line

            if current_paragraph and len(current_paragraph) >= _MIN_PARAGRAPH_LENGTH:
                paragraphs.append(
                    Paragraph(
                        index=len(paragraphs),
                        text=current_paragraph,
                        page=(len(paragraphs) // _PARAGRAPHS_PER_PAGE) + 1,
                    )
                )

        doc.close()
    except Exception as exc:
        logger.warning("[ContentExtraction] EPUB extraction failed for %s: %s", file_path, exc)

    return paragraphs, chapters


async def _extract_content(
    book_id: str,
    file_url: str,
    file_storage: FileStoragePort,
    reader_repo: ReaderRepo,
) -> bool:
    """Download a book file and extract its text content.

    Returns True if extraction was successful.
    """
    # Determine file extension from URL path (B-8: handles query strings and
    # uppercase extensions robustly).  Supported: PDF and EPUB.  Other formats
    # (mobi/azw etc.) are not parseable by the PyMuPDF track and are skipped.
    path = file_url.split("?", 1)[0].split("#", 1)[0]
    lower_path = path.lower()
    if lower_path.endswith(".epub"):
        ext = "epub"
    elif lower_path.endswith(".pdf"):
        ext = "pdf"
    else:
        logger.warning(
            "[ContentExtraction] Unsupported format for book_id=%s (%s) — skipping.",
            book_id,
            lower_path.rsplit(".", 1)[-1] if "." in lower_path else "?",
        )
        return False

    # Download to a temporary file
    tmp_path = None
    try:
        # Download from R2
        with tempfile.NamedTemporaryFile(suffix=f".{ext}", delete=False) as tmp:
            tmp_path = tmp.name

        download_result = await file_storage.download_to_path(file_url, tmp_path)
        if isinstance(download_result, Err):
            logger.warning(
                "[ContentExtraction] Failed to download book_id=%s: %s",
                book_id,
                download_result.unwrap_err(),
            )
            return False

        # Extract text
        if ext == "epub":
            paragraphs, chapters = await asyncio.to_thread(
                _extract_text_from_epub,
                tmp_path,
            )
        else:
            paragraphs, chapters = await asyncio.to_thread(
                _extract_text_from_pdf,
                tmp_path,
            )

        if not paragraphs:
            logger.warning(
                "[ContentExtraction] No paragraphs extracted for book_id=%s",
                book_id,
            )
            return False

        # Build BookContent entity
        content = BookContent(
            book_id=book_id,
            paragraphs=paragraphs,
            total_paragraphs=len(paragraphs),
            chapters=chapters,
            extracted_at=utc_now(),
        )

        # Persist to DB
        result = await reader_repo.upsert_book_content(content)
        if isinstance(result, Err):
            logger.error(
                "[ContentExtraction] Failed to persist content for book_id=%s: %s",
                book_id,
                result.unwrap_err(),
            )
            return False

        logger.info(
            "[ContentExtraction] Extracted %d paragraphs, %d chapters for book_id=%s",
            len(paragraphs),
            len(chapters),
            book_id,
        )
        return True

    except RuntimeError as exc:
        if "PyMuPDF" in str(exc):
            logger.error("[ContentExtraction] Missing dependency for book_id=%s: %s", book_id, exc)
            raise
        logger.error(
            "[ContentExtraction] Unexpected error for book_id=%s: %s",
            book_id,
            exc,
            exc_info=True,
        )
        return False
    except Exception as exc:
        logger.error(
            "[ContentExtraction] Unexpected error for book_id=%s: %s",
            book_id,
            exc,
            exc_info=True,
        )
        return False
    finally:
        # Clean up temp file
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except Exception as exc:
                logger.debug("[ContentExtraction] Failed to remove temp file %s: %s", tmp_path, exc)


async def run_content_extraction_loop(
    book_repo: BookRepo,
    reader_repo: ReaderRepo,
    file_storage: FileStoragePort,
    shutdown_event: asyncio.Event | None = None,
) -> None:
    """Continuous loop that extracts content for books missing it.

    Polls for books with file_url but no book_contents row,
    downloads the file, extracts text, and stores it.

    ``shutdown_event`` lets co-located jobs share a single event installed by
    the process entrypoint (so SIGTERM wakes them all instead of only the last
    registered handler).
    """
    logger.info("[ContentExtraction] Loop started (idle_sleep=%.0fs batch=%d).", _IDLE_SLEEP, _BATCH_SIZE)

    consecutive_errors = 0
    consecutive_successes = 0

    def _shutdown_is_set() -> bool:
        return shutdown_event is not None and shutdown_event.is_set()

    async def _sleep(seconds: float) -> None:
        if shutdown_event is None:
            await asyncio.sleep(seconds)
            return
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(shutdown_event.wait(), timeout=seconds)

    while not _shutdown_is_set():
        try:
            # Query books that have file_url but no content yet
            books_needing_extraction = await _find_books_needing_extraction(
                book_repo,
                _BATCH_SIZE,
            )

            if not books_needing_extraction:
                await _sleep(_IDLE_SLEEP)
                continue

            for book_id, file_url in books_needing_extraction:
                success = await _extract_content(
                    book_id,
                    file_url,
                    file_storage,
                    reader_repo,
                )
                if success:
                    consecutive_successes += 1
                    if consecutive_successes >= _ERROR_RESET_AFTER_SUCCESSES:
                        consecutive_errors = 0
                        consecutive_successes = 0
                else:
                    consecutive_successes = 0

        except asyncio.CancelledError:
            logger.info("[ContentExtraction] Loop cancelled — exiting.")
            raise
        except Exception as exc:
            consecutive_errors += 1
            consecutive_successes = 0
            logger.error(
                "[ContentExtraction] Error (occurrence #%d): %s",
                consecutive_errors,
                exc,
                exc_info=True,
            )
            await _sleep(min(300, _IDLE_SLEEP * (2 ** min(consecutive_errors, 5))))

    logger.info("[ContentExtraction] Loop exited cleanly.")


async def _find_books_needing_extraction(
    book_repo: BookRepo,
    limit: int,
) -> list[tuple[str, str]]:
    """Find books that have a file_url but no book_contents row.

    Returns list of (book_id, file_url) tuples.
    """
    from sqlalchemy import text as sql_text

    from infrastructure.database.engine import get_async_session_factory

    del book_repo  # query uses SQL directly; parameter kept for call-chain compatibility

    results: list[tuple[str, str]] = []

    try:
        factory = get_async_session_factory()
        async with factory() as session:
            # Find books with file_url but no content row
            # L-20: book_contents.book_id is INTEGER (migration 0038) — the old
            # string-cast of b.id in the join forced the planner to drop the
            # index on both sides; joining on native types uses the FK index.
            rows = await session.execute(
                sql_text("""
                    SELECT b.id, b.file_url
                    FROM books b
                    LEFT JOIN book_contents bc ON bc.book_id = b.id
                    WHERE b.file_url IS NOT NULL
                      AND b.file_url != ''
                      AND bc.book_id IS NULL
                    ORDER BY b.added_date DESC
                    LIMIT :limit
                """),
                {"limit": limit},
            )
            for row in rows:
                results.append((str(row.id), row.file_url))
    except Exception:
        logger.exception("[ContentExtraction] Failed to query books needing extraction")
        raise

    return results
