"""application/use_cases/harvest_search.py.

External search phase of the harvest pipeline.
Extracted from harvest_book_use_case.py in Stage 2.3 to reduce the
829-line god object.

Provides the language-aware two-pass scraper search as a standalone
async function that can be tested independently.
"""

from __future__ import annotations

import logging
from typing import Protocol

from application.ports.external.scraper_port import ScraperPort
from application.use_cases.harvest_shared import _SearchResult
from shared.errors import AppError
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


class _LoggerLike(Protocol):
    """Structural type for logging (avoids importing logger)."""

    def info(self, msg: str, *args: object) -> None: ...
    def warning(self, msg: str, *args: object) -> None: ...


async def search_external(
    scraper: ScraperPort,
    query: str,
    primary_lang: str,
    fallback_lang: str,
) -> Result[_SearchResult, AppError]:
    """Run a two-pass external search: primary language first, fallback second.

    Parameters
    ----------
    scraper:
        The scraper port to search with.
    query:
        The search query string.
    primary_lang:
        ISO language code for the first search pass.
    fallback_lang:
        ISO language code for the fallback search pass.

    Returns
    -------
    Ok(_SearchResult) when at least one candidate is found.
    Err(AppError.NOT_FOUND) when both passes yield nothing.

    """
    logger.info(
        "[Harvest._search_external] primary_lang=%r fallback_lang=%r query=%r",
        primary_lang,
        fallback_lang,
        query[:80],
    )

    # Primary-language pass
    primary_result = await scraper.search_books(query, language=primary_lang)
    if isinstance(primary_result, Ok) and primary_result.unwrap():
        candidates: list[dict] = primary_result.unwrap()
        logger.info(
            "[Harvest._search_external] primary succeeded — lang=%r candidates=%d",
            primary_lang,
            len(candidates),
        )
        return Ok(_SearchResult(candidates=candidates, found_lang=primary_lang))

    # Fallback-language pass
    logger.info(
        "[Harvest._search_external] primary empty/failed — trying fallback lang=%r",
        fallback_lang,
    )
    fallback_result = await scraper.search_books(query, language=fallback_lang)
    if isinstance(fallback_result, Ok) and fallback_result.unwrap():
        candidates = fallback_result.unwrap()
        logger.info(
            "[Harvest._search_external] fallback succeeded — lang=%r candidates=%d",
            fallback_lang,
            len(candidates),
        )
        return Ok(_SearchResult(candidates=candidates, found_lang=fallback_lang))

    # Both passes failed
    logger.warning(
        "[Harvest._search_external] both passes returned no results — query=%r",
        query[:80],
    )
    return Err(AppError.NOT_FOUND)
