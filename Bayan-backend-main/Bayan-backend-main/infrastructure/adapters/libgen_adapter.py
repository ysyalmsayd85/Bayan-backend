"""infrastructure/adapters/libgen_adapter.py.

──────────────────────────────────────────────────────────────────────────────
Library Genesis Scraper Adapter — Nuclear-Fallback Edition.

PHASE 21 CHANGES (vs. PHASE 11)
───────────────────────────────
🚀 Nuclear Fallback — inherits from :class:`BaseScraperAdapter`; every HTTP
   call goes through ``_safe_get`` / ``_safe_download`` which auto-escalates
   to ``curl_cffi`` on 403 / 503 / Cloudflare body.  The legacy adapter
   could not bypass any WAF; that was the root cause of "can't download
   any book" symptom.

🎯 Smart Scoring — every result dict now includes a ``score`` key (0-100)
   computed by :func:`_calculate_score` (ported from legacy
   ``services/scrapers/libgen.py``).  ``HarvestBookUseCase._download_payload``
   sorts candidates by ``score`` descending, so the best-matching book is
   tried first.

♻️ DRY — heuristics previously hand-rolled in this file
   (``_parse_size``, ``_clean``, Cloudflare detection) now come from
   ``shared/scraper_helpers`` and ``shared/text_normalize`` — single
   source of truth.

PRESERVED FROM PHASE 11
───────────────────────
* Multi-mirror loop (``libgen.is`` → ``.rs`` → ``.st``) — Nuclear Mode
  is engaged automatically the moment any mirror trips the WAF.
* ``_parse_row`` / ``_extract_row_md5`` / ``_extract_row_cover`` /
  ``_find_results_table`` / ``_normalise_language`` — every parsing
  helper kept verbatim.
* Language post-filter — Libgen's ``language`` column is matched
  against the requested ISO 639-1 code (``ar`` / ``en``).
* Cyclomatic complexity ≤ B(8) per Phase 11 audit.

CLEAN ARCHITECTURE COMPLIANCE
─────────────────────────────
* Implements :class:`ScraperPort` Protocol (search_books + download_book).
* Returns ``Result[T, AppError]``; no exceptions cross the port boundary.
* Constructor accepts zero infrastructure dependencies — DI-ready.
"""

from __future__ import annotations

import logging
import re
from typing import Final
from urllib.parse import quote_plus, urljoin

from bs4 import BeautifulSoup, Tag

from application.ports.external.scraper_port import ScraperPort
from infrastructure.adapters._scraper_base import BaseScraperAdapter, FetchResult
from shared.errors import AppError
from shared.result import Err, Ok, Result
from shared.scraper_helpers import parse_size
from shared.text_normalize import clean_search_query, fold_arabic

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Configuration
# ══════════════════════════════════════════════════════════════════════════════

_MIRRORS: Final[list[str]] = [
    "https://libgen.is",
    "https://libgen.rs",
    "https://libgen.st",
]

_SEARCH_PATH: Final[str] = "/search.php"
_TIMEOUT: Final[float] = 15.0
_MAX_RESULTS: Final[int] = 25
_MAX_FILE_BYTES: Final[int] = 200 * 1024 * 1024

_HEADERS_LIBGEN: Final[dict[str, str]] = {
    "Accept-Language": "en-US,en;q=0.9,ar;q=0.8",
    "Referer": "https://libgen.is/",
}
# أضف هذا الثابت في أعلى الملف
_HEADERS_ANNAS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

# ── Language alias map ───────────────────────────────────────────────────────
_LANG_ALIASES: Final[dict[str, frozenset[str]]] = {
    "ar": frozenset({"ar", "arabic", "ara"}),
    "en": frozenset({"en", "english", "eng"}),
}

# ── Negative-keyword filter (penalised in score) ─────────────────────────────
_NEGATIVE_KEYWORDS: Final[tuple[str, ...]] = (
    "summary",
    "review",
    "abstract",
    "notes",
    "ملخص",
    "مراجعة",
    "نبذة",
    "موجز",
)


# ══════════════════════════════════════════════════════════════════════════════
# Pure helpers  (no I/O, no state — fully testable in isolation)
# ══════════════════════════════════════════════════════════════════════════════


def _lang_matches(row_lang: str, requested_lang: str) -> bool:
    """Return True when *row_lang* belongs to the *requested_lang* family."""
    normalised = row_lang.strip().lower()
    return normalised in _LANG_ALIASES.get(requested_lang, frozenset({requested_lang}))


def _normalise_language(raw: str) -> str:
    """Normalise a Libgen language string to an ISO 639-1 code."""
    lower = raw.strip().lower()
    if lower.startswith("eng"):
        return "en"
    if lower.startswith("ara"):
        return "ar"
    return raw.strip()


def _extract_row_md5(mirror_col: Tag) -> str:
    """Extract the MD5 hash from the mirrors column of a Libgen result row."""
    for a_tag in mirror_col.find_all("a", href=True):
        href = a_tag.get("href", "")
        if not isinstance(href, str):
            continue
        if "md5=" in href.lower():
            match = re.search(r"md5=([a-fA-F0-9]+)", href, re.I)
            if match:
                return match.group(1)
    return ""


def _extract_row_cover(title_col: Tag, mirror: str) -> str | None:
    """Extract and resolve the cover thumbnail from the title column."""
    img = title_col.find("img")
    if img is None:
        return None
    src = img.get("src")
    if not src or not isinstance(src, str):
        return None
    return urljoin(mirror, src) if not src.startswith("http") else src


def _find_results_table(soup: BeautifulSoup) -> Tag | None:
    """Locate the Libgen results table in parsed HTML.

    Tries ``id="table3"`` first; falls back to the first table with ≥ 5
    header columns (older Libgen mirrors).
    """
    table = soup.find("table", {"id": "table3"})
    if isinstance(table, Tag):
        return table
    for candidate in soup.find_all("table"):
        if isinstance(candidate, Tag) and len(candidate.find_all("th")) >= 5:
            return candidate
    return None


def _clean(tag: Tag | None) -> str:
    """Return stripped text from a BeautifulSoup tag, or empty string."""
    return tag.get_text(separator=" ", strip=True) if tag else ""


def _calculate_score(result_title: str, target_title: str) -> int:
    """Compute a 0-100 match score for *result_title* vs *target_title*.

    Ported from legacy ``services/scrapers/libgen.py::_calculate_score``
    but uses the shared :func:`clean_search_query` for normalisation
    instead of a private regex (DRY).

    Algorithm
    ─────────
    1. Exact normalised match       → 100
    2. One string contains the other → 70
    3. Word-overlap ratio ≥ 0.6      → 30-50
    4. Negative-keyword penalty      → −50  (summary / ملخص / etc.)
    5. Otherwise                     → 0
    """
    if not target_title or not result_title:
        return 0

    n_result = clean_search_query(result_title)
    n_target = clean_search_query(target_title)

    if not n_target or not n_result:
        return 0

    # 1. Exact match
    if n_target == n_result:
        return 100

    # 2. Substring
    if n_target in n_result or n_result in n_target:
        return 70

    # 3. Word overlap
    target_words = set(n_target.split())
    result_words = set(n_result.split())
    if target_words:
        common = target_words & result_words
        ratio = len(common) / len(target_words)
        if ratio >= 0.6:
            return int(50 * ratio)

    # 4. Negative-keyword penalty
    folded_result = fold_arabic(result_title.lower())
    folded_target = fold_arabic(target_title.lower())
    if any(neg in folded_result for neg in _NEGATIVE_KEYWORDS) and not any(
        neg in folded_target for neg in _NEGATIVE_KEYWORDS
    ):
        return -50

    return 0


# ══════════════════════════════════════════════════════════════════════════════
# Adapter
# ══════════════════════════════════════════════════════════════════════════════


class LibgenAdapter(BaseScraperAdapter, ScraperPort):
    """Async scraper adapter for Library Genesis with Nuclear Fallback.

    Parameters
    ----------
    ──────────
    mirrors:
        Override the default mirror list (test injection).
    timeout_seconds:
        Per-request timeout for the standard mode.  Nuclear Mode
        doubles this internally.
    max_results:
        Maximum rows per search (forwarded as ``res=``).
    max_download_bytes:
        Guard against oversized files (defaults to 200 MB).

    """

    source_name = "libgen"

    def __init__(
        self,
        *,
        mirrors: list[str] | None = None,
        timeout_seconds: float = _TIMEOUT,
        max_results: int = _MAX_RESULTS,
        max_download_bytes: int = _MAX_FILE_BYTES,
    ) -> None:
        """Initialize the Libgen adapter."""
        super().__init__(
            timeout=timeout_seconds,
            max_download_bytes=max_download_bytes,
        )
        self._mirrors = mirrors or list(_MIRRORS)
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
        """Search Libgen and return language-filtered, score-sorted rows.

        Mirror strategy
        ───────────────
        Tries each mirror sequentially.  Because :class:`BaseScraperAdapter`
        activates Nuclear Mode after the first WAF hit, the second mirror
        starts in Nuclear Mode automatically — saving one redundant
        httpx attempt.
        """
        if not query or not query.strip():
            return Ok([])

        encoded = quote_plus(query.strip())
        last_error: AppError = AppError.UNAVAILABLE

        for mirror in self._mirrors:
            url = f"{mirror}{_SEARCH_PATH}?req={encoded}&res={self._max_results}&column=def&sort=def&sortmode=ASC"
            result = await self._fetch_search_page(mirror, url, query, language)

            if result.is_ok():
                return result

            err = result.unwrap_err()
            # NOT_FOUND or PARSE_ERROR are decisive — don't waste other mirrors.
            if err in (AppError.NOT_FOUND, AppError.PARSE_ERROR):
                return result
            last_error = err
            logger.info(
                "[%s] mirror %s failed (%s) → trying next mirror",
                self.source_name,
                mirror,
                err.name,
            )

        return Err(last_error)

    async def download_book(self, external_id: str) -> Result[bytes, AppError]:
        """Download a book by its MD5 ``external_id`` via Libgen ``get.php``."""
        if not external_id or not external_id.strip():
            return Err(AppError.INVALID_ARGUMENT)

        md5 = external_id.strip()

        last_error: AppError = AppError.UNAVAILABLE
        for mirror in self._mirrors:
            url = f"{mirror}/get.php?md5={md5}"
            result = await self._safe_download(url)
            if result.is_ok():
                return result
            last_error = result.unwrap_err()
            if last_error in (AppError.FILE_TOO_LARGE, AppError.INVALID_ARGUMENT):
                return result
            logger.info(
                "[%s] download mirror %s failed (%s) → trying next",
                self.source_name,
                mirror,
                last_error.name,
            )

        return Err(last_error)

    # ══════════════════════════════════════════════════════════════════════
    # Internal: fetch & parse
    # ══════════════════════════════════════════════════════════════════════

    async def _fetch_search_page(
        self,
        mirror: str,
        url: str,
        query: str,
        language: str,
    ) -> Result[list[dict], AppError]:
        """Fetch one mirror's search page and delegate parsing."""
        fetch_result = await self._safe_get(url)
        if fetch_result.is_err():
            return Err(fetch_result.unwrap_err())

        fetched: FetchResult = fetch_result.unwrap()
        return self._parse_results(fetched.text, mirror, query, language)

    def _parse_results(
        self,
        html: str,
        mirror: str,
        query: str,
        language: str,
    ) -> Result[list[dict], AppError]:
        """Parse Libgen HTML; post-filter by language; sort by score desc."""
        try:
            soup = BeautifulSoup(html, "html.parser")
        except OSError as exc:
            logger.warning("[%s] BS4 parse error: %s", self.source_name, exc)
            return Err(AppError.PARSE_ERROR)

        table = _find_results_table(soup)
        if table is None:
            logger.info("[%s] no results table on %s", self.source_name, mirror)
            return Ok([])

        rows: list[Tag] = table.find_all("tr")
        if len(rows) <= 1:
            return Ok([])

        results: list[dict] = []
        for row in rows[1:]:  # skip header row
            parsed = self._parse_row(row, mirror, query)
            if parsed is None:
                continue
            if not _lang_matches(parsed["language"], language):
                continue
            results.append(parsed)

        # Sort by score descending — best matches first
        results.sort(key=lambda r: r.get("score", 0), reverse=True)
        logger.info(
            "[%s] %d row(s) parsed from %s for lang=%s",
            self.source_name,
            len(results),
            mirror,
            language,
        )
        return Ok(results)

    # ──────────────────────────────────────────────────────────────────────
    # Row parser — kept small (≤ B complexity) by delegating to helpers
    # ──────────────────────────────────────────────────────────────────────

    def _parse_row(
        self,
        row: Tag,
        mirror: str,
        query: str,
    ) -> dict | None:
        """Parse one Libgen result row into the canonical dict shape.

        Returns ``None`` on any structural anomaly (missing cells,
        no MD5, …) — callers filter ``None`` out.
        """
        try:
            cols = row.find_all("td")
            if len(cols) < 9:
                return None

            # Column layout: id | author | title | publisher | year | pages |
            #                language | size | extension | mirrors…
            author = _clean(cols[1])
            title = _clean(cols[2])
            year = _clean(cols[4])
            language = _normalise_language(_clean(cols[6]))
            size_raw = _clean(cols[7])
            extension = _clean(cols[8]).lower()

            size_bytes = parse_size(size_raw)

            # MD5 lives in the mirrors column (col 9+)
            md5 = ""
            for col in cols[9:]:
                md5 = _extract_row_md5(col)
                if md5:
                    break

            if not title or not md5:
                return None

            cover_url = _extract_row_cover(cols[2], mirror)
            download_url = f"{mirror}/get.php?md5={md5}"
            score = _calculate_score(title, query)

            return {
                "external_id": md5,
                "title": title,
                "author": author,
                "year": year,
                "extension": extension,
                "size_bytes": size_bytes,
                "language": language,
                "cover_url": cover_url,
                "md5": md5,
                "download_url": download_url,
                "source": self.source_name,
                "score": score,
            }
        except OSError as exc:
            logger.warning("[%s] row parse skipped — %s", self.source_name, exc)
            return None
