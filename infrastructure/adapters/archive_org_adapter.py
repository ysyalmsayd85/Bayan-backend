"""infrastructure/adapters/archive_org_adapter.py.

──────────────────────────────────────────────────────────────────────────────
Archive.org Scraper Adapter — Nuclear-Fallback Edition.

PRIORITY #1 SOURCE
──────────────────
The legacy ``services/scrapers/scraper_manager.py`` ranked Archive.org as
``PRIORITY_SOURCES[0]``, and for good reason:

* Wide bilingual catalogue (Arabic *and* English).
* Reliable JSON API (``/advancedsearch.php``) — no HTML scraping needed.
* No Cloudflare in front of the search endpoint (Nuclear Fallback only
  kicks in if rate-limiting occurs).
* Stable identifier-based download URLs that never expire.

ARCHITECTURAL IMPROVEMENTS OVER LEGACY ``archive.py``
─────────────────────────────────────────────────────
1. **Returns ALL valid results**, not just the highest-scoring one.
   The legacy code returned ``best_doc`` only, robbing
   ``HarvestBookUseCase._download_payload`` of its retry options.
   We now return the full sorted list and let the use case pick.

2. **Metadata-API-resolved file URL.**  The legacy code assumed
   ``download/{id}/{id}.pdf`` exists, which fails ~30% of the time
   when the file is named differently (e.g.
   ``KitabAlAghani-v1.pdf``).  This adapter calls
   ``/metadata/{identifier}`` to look up the real filename, then
   selects the largest PDF/EPUB present.

3. **Confidence scoring via shared :func:`clean_search_query`** instead
   of the inline ``normalize_arabic`` regex — single source of truth.

4. **Language filter** — Archive.org's ``language`` field uses
   variants (``ara``, ``arabic``, ``ar``, …); we normalise and post-filter.

5. **Nuclear Fallback** — automatic ``curl_cffi`` retry if
   advancedsearch.php starts rate-limiting (rare but possible during
   indexer storms).

PRESERVED FROM LEGACY
─────────────────────
* ``identifier`` is the canonical ``external_id`` (the use case never
  parses it — opaque handle).
* ``_unse`` filter: skip "unsearchable" / incomplete uploads.
* Scoring algorithm: exact / substring / word-overlap / negative-keyword.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Final

from application.ports.external.scraper_port import ScraperPort
from infrastructure.adapters._scraper_base import BaseScraperAdapter, FetchResult
from shared.errors import AppError
from shared.result import Err, Ok, Result
from shared.text_normalize import clean_search_query, fold_arabic

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Configuration
# ══════════════════════════════════════════════════════════════════════════════

_BASE_URL: Final[str] = "https://archive.org"
_SEARCH_ENDPOINT: Final[str] = "/advancedsearch.php"
_METADATA_ENDPOINT: Final[str] = "/metadata"
_DOWNLOAD_ENDPOINT: Final[str] = "/download"

_TIMEOUT: Final[float] = 20.0
_MAX_RESULTS: Final[int] = 25
_MAX_FILE_BYTES: Final[int] = 200 * 1024 * 1024

_HEADERS_ARCHIVE: Final[dict[str, str]] = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "ar,en-US;q=0.9,en;q=0.8",
    "Referer": "https://archive.org/",
}
# أضف هذا الثابت في أعلى الملف
_HEADERS_ANNAS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

# Archive.org marks incomplete/un-OCR'd uploads with these suffixes.
# Filtering them out drastically improves download success rate.
_SKIP_IDENTIFIER_SUFFIXES: Final[tuple[str, ...]] = ("_unse", "-unse")
_SKIP_IDENTIFIER_SUBSTRINGS: Final[tuple[str, ...]] = ("_unse_", "-unse-")

# Negative-keyword filter (downranks summaries / reviews / commentary).
_NEGATIVE_KEYWORDS: Final[tuple[str, ...]] = (
    "summary",
    "review",
    "abstract",
    "notes",
    "commentary",
    "ملخص",
    "مراجعة",
    "نبذة",
    "موجز",
    "شرح",
)

# File extensions worth downloading, ordered by preference.
_PREFERRED_EXTENSIONS: Final[tuple[str, ...]] = (
    "pdf",
    "epub",
    "djvu",
    "mobi",
    "azw3",
)

# Search field selection — ``fl[]`` for advancedsearch.php
_SEARCH_FIELDS: Final[tuple[str, ...]] = (
    "identifier",
    "title",
    "creator",
    "year",
    "language",
    "mediatype",
    "format",
)

# Language alias map (Archive.org variants → ISO 639-1).
_LANG_ALIASES: Final[dict[str, frozenset[str]]] = {
    "ar": frozenset({"ar", "ara", "arabic"}),
    "en": frozenset({"en", "eng", "english"}),
}


# ══════════════════════════════════════════════════════════════════════════════
# Pure helpers
# ══════════════════════════════════════════════════════════════════════════════


def _should_skip_identifier(identifier: str) -> bool:
    """Return True for incomplete / placeholder Archive.org uploads."""
    if not identifier:
        return True
    lower = identifier.lower()
    if any(lower.endswith(s) for s in _SKIP_IDENTIFIER_SUFFIXES):
        return True
    return bool(any(s in lower for s in _SKIP_IDENTIFIER_SUBSTRINGS))


def _normalise_language(raw: object) -> str:
    """Normalise Archive.org's ``language`` field to an ISO 639-1 code.

    The field arrives as a string or a list-of-strings (mediatype-dependent).
    Returns an empty string when the language can't be determined.
    """
    if not raw:
        return ""
    if isinstance(raw, list):
        raw = raw[0] if raw else ""
    if not isinstance(raw, str):
        return ""
    lower = raw.strip().lower()
    for iso_code, aliases in _LANG_ALIASES.items():
        if lower in aliases:
            return iso_code
    # Best-effort prefix match: "ar"  → "ar",  "english" → "en"
    if lower.startswith("ar"):
        return "ar"
    if lower.startswith("en"):
        return "en"
    return lower[:2] if len(lower) >= 2 else ""


def _lang_matches(row_lang: str, requested_lang: str) -> bool:
    """Permissive language match — empty row_lang passes through."""
    if not row_lang or not requested_lang:
        return True
    return row_lang.lower() == requested_lang.lower()


def _calculate_score(result_title: str, target_title: str) -> int:
    """Compute a 0-100 match score for *result_title* vs *target_title*.

    Same algorithm shape as the Libgen / Anna's Archive adapters but
    with one Archive-specific tweak: the negative penalty is −150
    instead of −50 because Archive.org's catalogue contains many
    summaries and lectures-about-the-book that we explicitly want to
    suppress in favour of the original work.  (Inherited from legacy
    ``archive.py::calculate_confidence_score``.)
    """
    if not target_title or not result_title:
        return 0

    n_result = clean_search_query(result_title)
    n_target = clean_search_query(target_title)

    if not n_target or not n_result:
        return 0

    if n_target == n_result:
        return 100
    if n_target in n_result or n_result in n_target:
        return 70

    target_words = set(n_target.split())
    result_words = set(n_result.split())
    if target_words:
        common = target_words & result_words
        ratio = len(common) / len(target_words)
        if ratio >= 0.6:
            return int(50 * ratio)

    folded_result = fold_arabic(result_title.lower())
    folded_target = fold_arabic(target_title.lower())
    if any(neg in folded_result for neg in _NEGATIVE_KEYWORDS) and not any(
        neg in folded_target for neg in _NEGATIVE_KEYWORDS
    ):
        return -150  # Archive-specific stronger penalty

    return 0


def _build_search_query(query: str, language: str) -> str:
    """Compose an Archive.org Lucene-style query string.

    The query is anchored on the ``title`` field and constrained to
    book-like media types.  Language is added when the caller supplies
    a non-empty value; Archive.org honours ``language:(ara OR ar OR
    arabic)`` style alternation.

    Notes
    -----
    ─────
    The cleaned title is forwarded to Archive.org's full-text search
    engine, which already handles morphological variants, so we don't
    need to fold Arabic further at the query layer.

    """
    clean_q = re.sub(r'[":\\\(\)\[\]]', " ", query).strip()
    clean_q = re.sub(r"\s+", " ", clean_q)

    parts: list[str] = []
    parts.append(f"title:({clean_q})")
    parts.append("mediatype:(texts)")

    if language:
        aliases = _LANG_ALIASES.get(language.lower(), frozenset({language.lower()}))
        lang_clause = " OR ".join(aliases)
        parts.append(f"language:({lang_clause})")

    return " AND ".join(parts)


def _select_best_file(files: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Pick the best downloadable file from an Archive.org metadata response.

    Selection rules (highest priority first):
      1. Prefer files whose extension is in :data:`_PREFERRED_EXTENSIONS`.
      2. Among preferred files, prefer the largest size (better OCR /
         higher resolution).
      3. Fall back to the first file with any of the preferred extensions
         even when size is unknown.

    Returns ``None`` when no acceptable file exists.
    """
    if not files:
        return None

    candidates: list[tuple[int, int, dict[str, Any]]] = []
    for f in files:
        name = str(f.get("name", "")).lower()
        if not name:
            continue

        # Match by extension
        ext_match: str | None = None
        for ext in _PREFERRED_EXTENSIONS:
            if name.endswith(f".{ext}"):
                ext_match = ext
                break
        if ext_match is None:
            continue

        # Numeric size (string in Archive.org JSON)
        size_raw = f.get("size", "0")
        try:
            size_int = int(str(size_raw))
        except (ValueError, TypeError):
            size_int = 0

        # Lower priority index = more preferred extension
        priority = _PREFERRED_EXTENSIONS.index(ext_match)
        candidates.append((priority, -size_int, f))

    if not candidates:
        return None

    candidates.sort()  # priority asc, then size desc (via negation)
    return candidates[0][2]


# ══════════════════════════════════════════════════════════════════════════════
# Adapter
# ══════════════════════════════════════════════════════════════════════════════


class ArchiveOrgAdapter(BaseScraperAdapter, ScraperPort):
    """Async scraper adapter for Archive.org — priority #1 source.

    Parameters
    ----------
    ──────────
    base_url:
        Override the canonical URL (test injection).
    timeout_seconds:
        Per-request timeout for standard mode.
    max_results:
        Cap rows returned from ``advancedsearch.php``.
    max_download_bytes:
        Size guard for downloads.

    """

    source_name = "archive_org"

    def __init__(
        self,
        *,
        base_url: str = _BASE_URL,
        timeout_seconds: float = _TIMEOUT,
        max_results: int = _MAX_RESULTS,
        max_download_bytes: int = _MAX_FILE_BYTES,
    ) -> None:
        """Initialize the Archive.org adapter."""
        super().__init__(
            timeout=timeout_seconds,
            max_download_bytes=max_download_bytes,
        )
        self._base_url = base_url.rstrip("/")
        self._max_results = max_results

    # ──────────────────────────────────────────────────────────────────────
    # Override: site-specific headers
    # ──────────────────────────────────────────────────────────────────────

    def _default_headers(self) -> dict[str, str]:
        base: dict[str, str] = dict(super()._default_headers())
        base.update(_HEADERS_ANNAS)
        return base

    # ══════════════════════════════════════════════════════════════════════
    # ScraperPort implementation
    # ══════════════════════════════════════════════════════════════════════

    async def search_books(
        self,
        query: str,
        language: str = "ar",
    ) -> Result[list[dict], AppError]:
        """Search Archive.org via the JSON advancedsearch API."""
        if not query or not query.strip():
            return Ok([])

        lang_norm = language.lower().strip() if language else ""
        lucene_q = _build_search_query(query, lang_norm)

        # advancedsearch.php uses ``fl[]`` as a *repeated* key — httpx /
        # curl_cffi both accept a list value to encode it correctly.
        params: dict[str, Any] = {
            "q": lucene_q,
            "fl[]": list(_SEARCH_FIELDS),
            "output": "json",
            "rows": self._max_results,
            "page": 1,
        }

        url = f"{self._base_url}{_SEARCH_ENDPOINT}"
        logger.info("[%s] search query=%r lang=%s", self.source_name, query, lang_norm)

        fetch_result = await self._safe_get(url, params=params)
        if fetch_result.is_err():
            return Err(fetch_result.unwrap_err())

        fetched: FetchResult = fetch_result.unwrap()
        return self._parse_search_response(fetched, query, lang_norm)

    async def download_book(self, external_id: str) -> Result[bytes, AppError]:
        """Resolve the real file URL via metadata API, then download it."""
        if not external_id or not external_id.strip():
            return Err(AppError.INVALID_ARGUMENT)

        identifier = external_id.strip()

        # ── Step 1: metadata lookup ───────────────────────────────────────
        meta_result = await self._fetch_metadata(identifier)
        if meta_result.is_err():
            return Err(meta_result.unwrap_err())

        files: list[dict[str, Any]] = meta_result.unwrap()
        chosen = _select_best_file(files)
        if chosen is None:
            logger.info(
                "[%s] no acceptable file for identifier=%s",
                self.source_name,
                identifier,
            )
            return Err(AppError.NOT_FOUND)

        filename = str(chosen.get("name", ""))
        download_url = f"{self._base_url}{_DOWNLOAD_ENDPOINT}/{identifier}/{filename}"
        logger.info(
            "[%s] downloading %s (%s bytes)",
            self.source_name,
            download_url,
            chosen.get("size", "?"),
        )

        return await self._safe_download(download_url)

    # ══════════════════════════════════════════════════════════════════════
    # Internal: search-response parsing
    # ══════════════════════════════════════════════════════════════════════

    def _parse_search_response(
        self,
        fetched: FetchResult,
        query: str,
        language: str,
    ) -> Result[list[dict], AppError]:
        """Translate the advancedsearch JSON envelope into result dicts."""
        body = fetched.json()
        if body is None:
            logger.warning("[%s] JSON parse failed", self.source_name)
            return Err(AppError.PARSE_ERROR)

        docs = body.get("response", {}).get("docs", []) if isinstance(body, dict) else []
        if not docs:
            return Ok([])

        results: list[dict] = []
        for doc in docs:
            book = self._parse_doc(doc, query, language)
            if book is not None:
                results.append(book)

        # Sort by score desc — best matches first
        results.sort(key=lambda r: r.get("score", 0), reverse=True)
        logger.info(
            "[%s] %d result(s) after parsing (raw=%d) for query=%r",
            self.source_name,
            len(results),
            len(docs),
            query,
        )
        return Ok(results)

    def _parse_doc(
        self,
        doc: dict[str, Any],
        query: str,
        language: str,
    ) -> dict | None:
        """Translate one Archive.org doc into the canonical result shape."""
        identifier = str(doc.get("identifier", "")).strip()
        if not identifier or _should_skip_identifier(identifier):
            return None

        title_raw = doc.get("title", "")
        title = (title_raw[0] if isinstance(title_raw, list) and title_raw else str(title_raw)).strip()
        if not title:
            return None

        creator_raw = doc.get("creator", "")
        author = (creator_raw[0] if isinstance(creator_raw, list) and creator_raw else str(creator_raw)).strip()

        year = str(doc.get("year", "")).strip()
        lang = _normalise_language(doc.get("language"))

        # Post-filter by language when caller supplied one.
        if language and not _lang_matches(lang, language):
            return None

        # Format may be missing; we'll resolve real extension on download.
        # The legacy code hard-coded "pdf"; we follow suit for the
        # adapter-level metadata, but ``download_book`` selects the real
        # file dynamically via metadata API.
        extension = "pdf"
        score = _calculate_score(title, query)

        return {
            "external_id": identifier,
            "title": title,
            "author": author,
            "year": year,
            "extension": extension,
            "size_bytes": 0,  # unknown until metadata API
            "language": lang,
            "cover_url": f"{self._base_url}/services/img/{identifier}",
            "identifier": identifier,
            "download_url": (
                f"{self._base_url}{_DOWNLOAD_ENDPOINT}/{identifier}/{identifier}.pdf"
            ),  # best-guess; real URL via metadata
            "source": self.source_name,
            "score": score,
        }

    # ══════════════════════════════════════════════════════════════════════
    # Internal: metadata API
    # ══════════════════════════════════════════════════════════════════════

    async def _fetch_metadata(
        self,
        identifier: str,
    ) -> Result[list[dict[str, Any]], AppError]:
        """Fetch ``/metadata/{identifier}`` and return its files list.

        The metadata response is well-known:

        .. code-block:: json

            {
              "metadata": {...},
              "files":    [{"name": "…", "format": "PDF", "size": "…"}, …],
              …
            }
        """
        url = f"{self._base_url}{_METADATA_ENDPOINT}/{identifier}"
        fetch_result = await self._safe_get(url)
        if fetch_result.is_err():
            return Err(fetch_result.unwrap_err())

        body = fetch_result.unwrap().json()
        if not isinstance(body, dict):
            return Err(AppError.PARSE_ERROR)

        files = body.get("files", [])
        if not isinstance(files, list):
            return Err(AppError.PARSE_ERROR)

        # Filter to dicts only (defensive against API shape drift)
        files_clean: list[dict[str, Any]] = [f for f in files if isinstance(f, dict)]
        if not files_clean:
            return Err(AppError.NOT_FOUND)

        return Ok(files_clean)
