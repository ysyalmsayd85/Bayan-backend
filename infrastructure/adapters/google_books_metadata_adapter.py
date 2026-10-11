"""infrastructure/adapters/google_books_metadata_adapter.py.

──────────────────────────────────────────────────────────────────────────────
Google Books Metadata Adapter — Language Bridge Edition.

PURPOSE
───────
Implements :class:`application.use_cases.index_channel_document_use_case.
BookMetadataPort` by calling the public Google Books v1 ``volumes``
search endpoint and translating the response into the canonical
:class:`BookMetadata` DTO.

LANGUAGE BRIDGE PATTERN
───────────────────────
Ported from legacy ``services/global_search.fetch_live_book_from_api``:
when the caller prefers Arabic, the adapter issues **two** queries:

  1. ``GET …/volumes?q={query}&langRestrict=ar&maxResults=1``
  2. If pass 1 returns zero items → fallback:
     ``GET …/volumes?q={query}&maxResults=1``  (no restriction)

This two-pass strategy maximises the chance of finding metadata for
Arabic-translated books whose canonical entry is English-only (e.g.
"الخيميائي" → "The Alchemist" by Paulo Coelho).

DESIGN NOTES
────────────
* No Cloudflare in front of ``googleapis.com`` — a plain
  :class:`httpx.AsyncClient` is sufficient.  We don't inherit from
  :class:`BaseScraperAdapter` because the Nuclear Fallback machinery
  would be dead weight for this endpoint.
* The API key is OPTIONAL: Google Books supports anonymous use up to
  ~1,000 queries/day per IP.  Set ``GOOGLE_BOOKS_API_KEY`` env var to
  bypass the limit.
* Timeout is short (8 s) — channel indexing is a synchronous gate; a
  slow metadata fetch should fail fast and fall back to filename-derived
  metadata.

CLEAN ARCHITECTURE COMPLIANCE
─────────────────────────────
* Implements the Protocol via structural subtyping.
* Returns ``Result[T, AppError]`` from every method.
* Zero dependencies on Application or Domain layers beyond the
  Port import.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import Any, Final

import httpx

from application.use_cases.index_channel_document_use_case import (
    BookMetadata,
    BookMetadataPort,
)
from shared.errors import AppError
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Configuration
# ══════════════════════════════════════════════════════════════════════════════

_API_ENDPOINT: Final[str] = "https://www.googleapis.com/books/v1/volumes"
_TIMEOUT: Final[float] = 8.0
_MAX_RESULTS: Final[int] = 1  # we only need the top match

_HEADERS: Final[dict[str, str]] = {
    "User-Agent": ("Mozilla/5.0 (compatible; ZamzamLibraryBot/1.0; +https://t.me/zamzam_library)"),
    "Accept": "application/json",
    "Accept-Language": "ar,en-US;q=0.9,en;q=0.8",
}

# Sentinel for unknown author — preserved from legacy
# ``services/global_search.fetch_live_book_from_api``.
_UNKNOWN_AUTHOR: Final[str] = "غير معروف"

# Default description when the volume has no synopsis.  Matches legacy.
_DEFAULT_DESCRIPTION: Final[str] = "تمت أرشفة هذا الكتاب آلياً."


# ══════════════════════════════════════════════════════════════════════════════
# Adapter
# ══════════════════════════════════════════════════════════════════════════════


class GoogleBooksMetadataAdapter(BookMetadataPort):
    """Google Books v1 volumes adapter with Arabic-first Language Bridge.

    Parameters
    ----------
    ──────────
    api_key:
        Optional Google API key.  Anonymous calls work but are
        rate-limited per source IP — supply a key for production.
    endpoint:
        Override the canonical URL (test injection).
    timeout_seconds:
        Per-call timeout.  Two calls = up to ``2 × timeout`` total.

    """

    def __init__(
        self,
        *,
        api_key: str | None = None,
        endpoint: str = _API_ENDPOINT,
        timeout_seconds: float = _TIMEOUT,
    ) -> None:
        """Initialize the Google Books metadata adapter."""
        self._endpoint = endpoint
        self._timeout = timeout_seconds
        self._api_key = api_key.strip() if api_key else None

        # Reused across requests — connection pool & TLS session win.
        self._client: httpx.AsyncClient | None = None

    # ──────────────────────────────────────────────────────────────────────
    # Lifecycle
    # ──────────────────────────────────────────────────────────────────────

    def _http_client(self) -> httpx.AsyncClient:
        """Return a live :class:`httpx.AsyncClient`, creating one on first use."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                headers=_HEADERS,
                follow_redirects=True,
                timeout=httpx.Timeout(self._timeout),
                http2=True,
            )
        return self._client

    async def aclose(self) -> None:
        """Close the underlying client (called by the bootstrap teardown)."""
        if self._client is not None and not self._client.is_closed:
            try:
                await self._client.aclose()
            except OSError as exc:
                logger.debug("[GoogleBooks] aclose error: %s", exc)
            finally:
                self._client = None

    # ══════════════════════════════════════════════════════════════════════
    # BookMetadataPort implementation
    # ══════════════════════════════════════════════════════════════════════

    async def get_metadata(
        self,
        query: str,
        *,
        prefer_language: str = "ar",
    ) -> Result[BookMetadata, AppError]:
        """Two-pass metadata lookup with Language Bridge fallback."""
        if not query or not query.strip():
            return Err(AppError.INVALID_ARGUMENT)

        clean_query = query.strip()
        lang = (prefer_language or "").strip().lower()

        # ── Pass 1: restricted to preferred language ──────────────────────
        if lang:
            first = await self._query_volumes(clean_query, lang_restrict=lang)
            if first.is_ok():
                logger.debug(
                    "[GoogleBooks] hit on pass 1 (lang=%s) for query=%r",
                    lang,
                    clean_query[:60],
                )
                return first
            err1 = first.unwrap_err()
            if err1 == AppError.UNAVAILABLE:
                # Network failure — don't waste a second call.
                return first

        # ── Pass 2: unrestricted ──────────────────────────────────────────
        second = await self._query_volumes(clean_query, lang_restrict=None)
        if second.is_ok():
            logger.debug(
                "[GoogleBooks] hit on pass 2 (unrestricted) for query=%r",
                clean_query[:60],
            )
        else:
            logger.info(
                "[GoogleBooks] no metadata for query=%r (final err=%s)",
                clean_query[:60],
                second.unwrap_err().name,
            )
        return second

    # ══════════════════════════════════════════════════════════════════════
    # Internal: single API call
    # ══════════════════════════════════════════════════════════════════════

    async def _query_volumes(
        self,
        query: str,
        *,
        lang_restrict: str | None,
    ) -> Result[BookMetadata, AppError]:
        """Execute one Google Books v1 query and map the response."""
        params: dict[str, Any] = {
            "q": query,
            "maxResults": _MAX_RESULTS,
        }
        if lang_restrict:
            params["langRestrict"] = lang_restrict
        if self._api_key:
            params["key"] = self._api_key

        try:
            resp = await asyncio.wait_for(
                self._http_client().get(self._endpoint, params=params),
                timeout=self._timeout,
            )
        except TimeoutError:
            logger.info(
                "[GoogleBooks] timeout (lang=%s) for query=%r",
                lang_restrict,
                query[:60],
            )
            return Err(AppError.UNAVAILABLE)
        except httpx.HTTPError as exc:
            logger.info("[GoogleBooks] HTTP error: %s", exc)
            return Err(AppError.UNAVAILABLE)

        if resp.status_code == 429:
            logger.warning(
                "[GoogleBooks] rate-limited (HTTP 429) — consider setting GOOGLE_BOOKS_API_KEY",
            )
            return Err(AppError.RATE_LIMITED)
        if resp.status_code == 403:
            logger.warning("[GoogleBooks] HTTP 403 forbidden — bad/missing API key?")
            return Err(AppError.EXTERNAL_ERROR)
        if resp.status_code >= 500:
            return Err(AppError.UNAVAILABLE)
        if resp.status_code >= 400:
            return Err(AppError.EXTERNAL_ERROR)

        try:
            body = resp.json()
        except (ValueError, TypeError) as exc:
            logger.warning("[GoogleBooks] JSON decode error: %s", exc)
            return Err(AppError.PARSE_ERROR)

        if not isinstance(body, dict):
            return Err(AppError.PARSE_ERROR)

        items = body.get("items", [])
        if not isinstance(items, list) or not items:
            return Err(AppError.NOT_FOUND)

        metadata = _map_volume_to_metadata(items[0])
        return Ok(metadata)


# ══════════════════════════════════════════════════════════════════════════════
# Pure mapper (no I/O — easily unit-tested)
# ══════════════════════════════════════════════════════════════════════════════


def _map_volume_to_metadata(volume: Mapping[str, Any]) -> BookMetadata:
    """Translate a Google Books ``volumes`` item into :class:`BookMetadata`.

    Defensive across response variations:
      * ``volumeInfo.title``        — required.  Fallback to "".
      * ``volumeInfo.authors``      — list of strings.  Joined with ", ".
                                       Empty list → "غير معروف".
      * ``volumeInfo.description``  — string.  Empty → default sentence.
      * ``volumeInfo.language``     — ISO 639-1 code.  Best-effort.
    """
    info = volume.get("volumeInfo", {}) if isinstance(volume, dict) else {}
    if not isinstance(info, dict):
        info = {}

    title = str(info.get("title", "")).strip()

    authors_raw = info.get("authors", [])
    if isinstance(authors_raw, list) and authors_raw:
        author = ", ".join(str(a).strip() for a in authors_raw if a)
    else:
        author = _UNKNOWN_AUTHOR

    description = str(info.get("description", "")).strip()
    if not description:
        description = _DEFAULT_DESCRIPTION

    language = str(info.get("language", "")).strip().lower()

    return BookMetadata(
        title=title,
        author=author or _UNKNOWN_AUTHOR,
        description=description,
        language=language,
    )
