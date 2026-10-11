"""application/use_cases/harvest_download.py.

Download and persist phases of the harvest pipeline.
Extracted from harvest_book_use_case.py in Stage 2.3 to reduce the
829-line god object.

Provides the candidate download loop and file storage persist + publish
as standalone async functions.
"""

from __future__ import annotations

import logging

from application.ports.external.file_storage_port import FileStoragePort
from application.ports.external.scraper_port import ScraperPort
from application.use_cases.harvest_shared import _MAX_FAILED_SOURCES, _DownloadResult
from application.use_cases.upload_book_use_case import (
    UploadBookInput,
    UploadBookUseCase,
)
from shared.errors import AppError
from shared.ids import BookId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


async def download_payload(
    scraper: ScraperPort,
    candidates: list[dict],
) -> Result[_DownloadResult, tuple[AppError, frozenset[str]]]:
    """Attempt to download from each candidate source in order.

    Respects the ``_MAX_FAILED_SOURCES`` hard limit.  Returns
    ``Ok(_DownloadResult)`` on the first successful download.
    Returns ``Err((AppError.UNAVAILABLE, failed_sources))`` when all
    candidates are exhausted.

    Parameters
    ----------
    scraper:
        The scraper port to download from.
    candidates:
        List of candidate dicts with ``source``, ``identifier``/``external_id``,
        and ``extension`` keys.

    """
    failed_sources: set[str] = set()

    for candidate in candidates:
        source = candidate.get("source", "unknown")
        external_id = candidate.get("identifier") or candidate.get("external_id", "")
        ext = candidate.get("extension", "pdf").lstrip(".")

        if source in failed_sources:
            logger.info("[Harvest._download_payload] skipping failed source: %s", source)
            continue

        if len(failed_sources) >= _MAX_FAILED_SOURCES:
            logger.warning(
                "[Harvest._download_payload] max failed sources (%d) reached",
                _MAX_FAILED_SOURCES,
            )
            break

        if not external_id:
            logger.debug(
                "[Harvest._download_payload] skipping candidate with no external_id: %r",
                candidate,
            )
            failed_sources.add(source)
            continue

        logger.info(
            "[Harvest._download_payload] trying source=%s external_id=%s",
            source,
            external_id,
        )

        # C-4: isinstance + .unwrap_err() — no .value access.
        dl_result = await scraper.download_book(external_id)
        if isinstance(dl_result, Err):
            logger.warning(
                "[Harvest._download_payload] download failed from source=%s: %s",
                source,
                dl_result.unwrap_err(),
            )
            failed_sources.add(source)
            continue

        content: bytes = dl_result.unwrap()
        if not content:
            logger.warning("[Harvest._download_payload] empty file from source=%s", source)
            failed_sources.add(source)
            continue

        logger.info(
            "[Harvest._download_payload] downloaded %d bytes from source=%s",
            len(content),
            source,
        )
        return Ok(_DownloadResult(content=content, extension=ext, source=source))

    return Err((AppError.UNAVAILABLE, frozenset(failed_sources)))


async def persist_and_publish(
    file_storage: FileStoragePort,
    upload_use_case: UploadBookUseCase,
    download: _DownloadResult,
    book_id: BookId,
    title: str,
    author: str,
) -> Result[str, AppError]:
    """Save downloaded bytes to object storage and patch BookRepo.

    Unlike the legacy Telegram flow, the saved object is PERMANENT — there
    is no temp-file cleanup step, because the stored object *is* the file
    that Web/Mobile/Telegram will download.

    Parameters
    ----------
    file_storage:
        File storage port (R2 in production).
    upload_use_case:
        Upload use case that patches Book.file_url.
    download:
        The download result containing content, extension, and source.
    book_id:
        The book ID to update.
    title:
        Book title (for logging).
    author:
        Book author (for logging).

    Returns
    -------
    Ok(file_url) on full success.
    Err(AppError) on any intermediate failure.

    """
    # Step A: Save bytes to object storage (R2 in production) → universal URL
    save_result = await file_storage.save_file(download.content, download.extension)
    if isinstance(save_result, Err):
        logger.error(
            "[Harvest._persist_and_publish] FileStorage.save_file failed: %s",
            save_result.unwrap_err(),
        )
        return Err(AppError.INTERNAL)

    file_url: str = save_result.unwrap()
    logger.info(
        "[Harvest._persist_and_publish] file stored — url=%s source=%s",
        file_url,
        download.source,
    )

    # Step B: Patch the Book aggregate with the universal file_url
    publish_result = await upload_use_case(
        UploadBookInput(
            book_id=book_id,
            file_uri=file_url,
            file_ext=download.extension,
        )
    )

    if isinstance(publish_result, Err):
        err = publish_result.unwrap_err()
        logger.error(
            "[Harvest._persist_and_publish] publish (Book.file_url patch) failed: %s",
            err,
        )
        return Err(err)

    publish_output = publish_result.unwrap()
    logger.info(
        "[Harvest._persist_and_publish] publish complete — book_id=%s url=%s",
        book_id,
        publish_output.file_url,
    )
    return Ok(publish_output.file_url)
