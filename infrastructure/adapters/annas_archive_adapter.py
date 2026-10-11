"""infrastructure/adapters/annas_archive_adapter.py.

──────────────────────────────────────────────────────────────────────────────
Anna's Archive Scraper Adapter — Nuclear-Fallback Edition.

PHASE 21 CHANGES
────────────────
🚀 Nuclear Fallback — inherits from :class:`BaseScraperAdapter`; the
   *huge* gain for this adapter because Anna's Archive sits behind
   Cloudflare 100% of the time.  The legacy adapter had a manual
   ``_is_cloudflare_challenge`` checker but no way to BYPASS the
   challenge — it just returned ``RATE_LIMITED`` and gave up.  This
   version automatically retries with ``curl_cffi`` browser
   impersonation.

🎯 Smart Scoring — every result dict now includes a ``score`` key
   (0-100) computed by :func:`_calculate_score`.  Anna's Archive
   often returns broad fuzzy matches, so scoring is essential.

♻️ DRY — ``parse_size`` and Cloudflare detection are imported from
   ``shared/scraper_helpers``.  The legacy ``_is_cloudflare_challenge``
   was a duplicate of the shared one and has been removed.

PRESERVED
─────────
* ``_classify_div`` heuristic — Anna's Archive uses a
  visually-styled grid of ``<div>`` cells, NOT a table.  Each card
  is an ``<a>`` containing freeform divs that may carry the
  extension, size, language, year, or author.  ``_classify_div``
  inspects each div's content and tags it.  This is the core
  parsing intelligence.
* ``_find_download_link`` — Anna's Archive download pages have
  multiple "slow download" / "fast download" links; we pick the
  first concrete file URL.
* Two-step download (``_extract_download_url`` →
  ``_safe_download``).
* Parallel detail-page enrichment via :func:`asyncio.gather`.

CLEAN ARCHITECTURE COMPLIANCE
─────────────────────────────
* Implements :class:`ScraperPort` Protocol.
* Returns ``Result[T, AppError]`` exclusively.
* Constructor accepts zero infrastructure dependencies.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any, Final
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

_BASE_URL: Final[str] = "https://annas-archive.org"
_SEARCH_PATH: Final[str] = "/search"
_TIMEOUT: Final[float] = 20.0
_DETAIL_TIMEOUT: Final[float] = 10.0
_MAX_FILE_BYTES: Final[int] = 200 * 1024 * 1024

# Anna's Archive sets its own preferred Accept-Language; we leave the rest
# of the headers to the base class so curl_cffi impersonate profiles align.
_HEADERS_ANNAS: Final[dict[str, str]] = {
    "Accept-Language": "en-US,en;q=0.9,ar;q=0.8",
    "Referer": "https://annas-archive.org/",
}

# Pattern matching a concrete book file in a download URL (post-detail-page).
_FILE_EXT_RE: Final[re.Pattern[str]] = re.compile(
    r"\.(epub|pdf|mobi|azw3?|fb2|djvu|zip)(\?.*)?$",
    re.IGNORECASE,
)

# Negative keywords for scoring (summaries / reviews are downranked).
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
# Pure helpers
# ══════════════════════════════════════════════════════════════════════════════


def _clean(tag: Tag | None) -> str:
    """Return stripped text from a BeautifulSoup tag, or empty string."""
    return tag.get_text(separator=" ", strip=True) if tag else ""


def _extract_md5(href: str) -> str:
    """Extract the MD5 hash from an Anna's Archive ``/md5/<hash>`` URL."""
    m = re.search(r"/md5/([a-fA-F0-9]+)", href)
    if m:
        return m.group(1)
    # Fallback for ``/isbn/...`` or other shapes
    return href.strip("/").split("/")[-1]


def _extract_cover_url(a_tag: Tag, base: str) -> str | None:
    """Extract and resolve the cover thumbnail from a result card."""
    img = a_tag.find("img")
    if img is None:
        return None
    src = img.get("src")
    if not src or not isinstance(src, str):
        return None
    return urljoin(base, src) if not src.startswith("http") else src


def _classify_div(text: str) -> dict[str, Any]:
    """Classify a card-level ``<div>`` by its textual content.

    Anna's Archive returns each result as an ``<a>`` containing freeform
    ``<div>`` children that may hold:

    * The book's metadata header (``"PDF · 2.5 MB · English"``).
    * The publication year (a bare ``"YYYY"``).
    * The author name (often comma-separated).
    * The title (longest substantive text).

    Returning a structured classification lets ``_parse_card`` walk the
    divs in order and assign each piece of metadata correctly.
    """
    result: dict[str, Any] = {
        "ext": "",
        "size_bytes": 0,
        "language": "",
        "year": "",
        "is_author": False,
        "is_title_candidate": False,
    }

    # Header line: "<ext> · <size> · <lang>"
    meta = re.match(
        r"^(?P<ext>[A-Za-z]{2,5})\s*[·•,]\s*"
        r"(?P<size>[\d.,]+\s*[KMGT]?[Bi]?[Bb])\s*[·•,]\s*"
        r"(?P<lang>[A-Za-z]{2,})",
        text,
        re.IGNORECASE,
    )
    if meta:
        result["ext"] = meta.group("ext").lower()
        result["size_bytes"] = parse_size(meta.group("size"))
        lang_raw = meta.group("lang").lower()
        if "english" in lang_raw or lang_raw == "en":
            result["language"] = "en"
        elif "arabic" in lang_raw or lang_raw == "ar":
            result["language"] = "ar"
        else:
            result["language"] = lang_raw
        return result

    # Bare year
    if re.fullmatch(r"\d{4}", text.strip()):
        result["year"] = text.strip()
        return result

    # Comma-heavy short text → likely author
    if "," in text and len(text) < 120:
        result["is_author"] = True
        return result

    # Anything else of reasonable length → title candidate
    if 0 < len(text) < 300:
        result["is_title_candidate"] = True
    return result


def _find_download_link(soup: BeautifulSoup) -> str | None:
    """Locate the most-likely direct file URL on an Anna's Archive detail page."""
    # Priority 1: anchors whose text contains "download"
    for a in soup.find_all("a", href=True):
        href = a.get("href", "")
        if not isinstance(href, str) or not href.startswith("http"):
            continue
        if "download" in _clean(a).lower():
            return href

    # Priority 2: any anchor pointing to a recognised book extension
    for a in soup.find_all("a", href=True):
        href = a.get("href", "")
        if not isinstance(href, str) or not href.startswith("http"):
            continue
        if _FILE_EXT_RE.search(href):
            return href

    return None


def _calculate_score(result_title: str, target_title: str) -> int:
    """Compute a 0-100 match score for the result title vs the query.

    Same algorithm as :func:`libgen_adapter._calculate_score` for
    consistency.  Pulled in via copy rather than imported because the
    function is small enough that a shared module would be over-DRY
    (each adapter may evolve its scoring independently).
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
        return -50

    return 0


def _lang_matches(row_lang: str, requested_lang: str) -> bool:
    """Return True when *row_lang* (already normalised) matches *requested_lang*."""
    if not row_lang or not requested_lang:
        return True  # be permissive when language data is missing
    return row_lang.strip().lower().startswith(requested_lang.lower())


# ══════════════════════════════════════════════════════════════════════════════
# Adapter
# ══════════════════════════════════════════════════════════════════════════════


class AnnasArchiveAdapter(BaseScraperAdapter, ScraperPort):
    """Async scraper adapter for Anna's Archive with Nuclear Fallback.

    Parameters
    ----------
    ──────────
    base_url:
        Override the canonical URL (test injection / mirror support).
    timeout_seconds:
        Per-request timeout for standard mode.  Nuclear Mode internally
        doubles this.
    max_download_bytes:
        Size guard for downloads.  Defaults to 200 MB.
    fetch_details:
        When True (default), the search step launches parallel detail-page
        fetches via :func:`asyncio.gather` to resolve concrete download
        URLs.  Disable for faster, metadata-only searches.

    """

    source_name = "annas_archive"

    def __init__(
        self,
        *,
        base_url: str = _BASE_URL,
        timeout_seconds: float = _TIMEOUT,
        max_download_bytes: int = _MAX_FILE_BYTES,
        fetch_details: bool = True,
    ) -> None:
        """Initialize the Anna's Archive adapter."""
        super().__init__(
            timeout=timeout_seconds,
            max_download_bytes=max_download_bytes,
        )
        self._base = base_url.rstrip("/")
        self._fetch_details = fetch_details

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
        """Search Anna's Archive and return language-filtered, scored rows."""
        if not query or not query.strip():
            return Ok([])

        lang = (language or "").strip()
        encoded = quote_plus(query.strip())
        url = f"{self._base}{_SEARCH_PATH}?q={encoded}&lang={lang}&ext=&content=book_any&sort="
        logger.info("[%s] GET %s", self.source_name, url)

        fetch_result = await self._safe_get(url)
        if fetch_result.is_err():
            return Err(fetch_result.unwrap_err())

        fetched: FetchResult = fetch_result.unwrap()
        parse_result = self._parse_search_results(fetched.text, query)
        if parse_result.is_err():
            return parse_result

        books = parse_result.unwrap()

        # Post-filter by language (best-effort — many cards lack the field)
        if lang:
            books = [b for b in books if _lang_matches(b.get("language", ""), lang)]

        # Detail enrichment for download URL discovery
        if self._fetch_details and books:
            books = await self._enrich_with_details(books)

        # Sort by score desc (high-confidence matches first)
        books.sort(key=lambda r: r.get("score", 0), reverse=True)

        logger.info(
            "[%s] %d result(s) for query=%r lang=%s",
            self.source_name,
            len(books),
            query,
            lang,
        )
        return Ok(books)

    async def download_book(self, external_id: str) -> Result[bytes, AppError]:
        """Download a book by MD5 — resolves the detail page first."""
        if not external_id or not external_id.strip():
            return Err(AppError.INVALID_ARGUMENT)

        detail_url = f"{self._base}/md5/{external_id.strip()}"
        link_result = await self._extract_download_url(detail_url)
        if link_result.is_err():
            return Err(link_result.unwrap_err())

        return await self._safe_download(link_result.unwrap())

    # ══════════════════════════════════════════════════════════════════════
    # Internal: search-page parsing
    # ══════════════════════════════════════════════════════════════════════

    def _parse_search_results(
        self,
        html: str,
        query: str,
    ) -> Result[list[dict], AppError]:
        """Parse the search-page HTML into a list of book dicts."""
        try:
            soup = BeautifulSoup(html, "html.parser")
        except OSError as exc:
            logger.error("[%s] HTML parse error: %s", self.source_name, exc)
            return Err(AppError.PARSE_ERROR)

        result_links = soup.find_all("a", href=re.compile(r"^/md5/|^/isbn/"))
        if not result_links:
            return Ok([])

        books: list[dict] = []
        for a_tag in result_links:
            book = self._parse_card(a_tag, query)
            if book:
                books.append(book)
        return Ok(books)

    def _parse_card(self, a_tag: Tag, query: str) -> dict | None:
        """Parse one ``<a>`` result card into the canonical dict shape."""
        try:
            href = str(a_tag.get("href", ""))
            external_id = _extract_md5(href)
            cover_url = _extract_cover_url(a_tag, self._base)

            title: str = ""
            author: str = ""
            extension: str = ""
            size_bytes: int = 0
            language: str = ""
            year: str = ""

            for div in a_tag.find_all("div"):
                text = _clean(div)
                if not text:
                    continue
                info = _classify_div(text)

                if info["ext"]:
                    extension = info["ext"]
                    size_bytes = info["size_bytes"]
                    language = info["language"]
                    continue
                if info["year"]:
                    year = info["year"]
                    continue
                if info["is_author"] and not author:
                    author = text
                    continue
                if info["is_title_candidate"] and len(text) > len(title):
                    title = text

            # Fallback: use anchor's own text if no title candidate matched
            if not title:
                title = _clean(a_tag)[:100]

            title = title.strip()
            if not title or not external_id:
                return None

            score = _calculate_score(title, query)

            return {
                "external_id": external_id,
                "title": title,
                "author": author.strip(),
                "year": year,
                "extension": extension,
                "size_bytes": size_bytes,
                "language": language,
                "cover_url": cover_url,
                "md5": external_id,
                "download_url": "",  # filled by _enrich_with_details
                "detail_url": urljoin(self._base, href),
                "source": self.source_name,
                "score": score,
            }
        except OSError as exc:
            logger.warning("[%s] card parse skipped — %s", self.source_name, exc)
            return None

    # ══════════════════════════════════════════════════════════════════════
    # Internal: detail-page enrichment (parallel)
    # ══════════════════════════════════════════════════════════════════════

    async def _enrich_with_details(self, books: list[dict]) -> list[dict]:
        """Resolve every book's concrete ``download_url`` in parallel.

        Failures are non-fatal — books keep their empty ``download_url``
        so the caller can decide whether to retry the detail fetch or
        skip the candidate.
        """
        tasks = [self._extract_download_url(b["detail_url"]) for b in books]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        enriched: list[dict] = []
        for book, res in zip(books, results, strict=False):
            if isinstance(res, BaseException):
                logger.debug(
                    "[%s] detail fetch exception for %s: %s",
                    self.source_name,
                    book.get("detail_url"),
                    res,
                )
                enriched.append(book)
                continue
            if isinstance(res, Result) and res.is_ok():
                enriched.append({**book, "download_url": res.unwrap()})
            else:
                enriched.append(book)
        return enriched

    async def _extract_download_url(
        self,
        detail_url: str,
    ) -> Result[str, AppError]:
        """Fetch a detail page and extract its concrete file URL."""
        fetch_result = await self._safe_get(detail_url, timeout=_DETAIL_TIMEOUT)
        if fetch_result.is_err():
            return Err(fetch_result.unwrap_err())

        fetched: FetchResult = fetch_result.unwrap()
        try:
            soup = BeautifulSoup(fetched.text, "html.parser")
        except OSError:
            return Err(AppError.PARSE_ERROR)

        link = _find_download_link(soup)
        return Ok(link) if link else Err(AppError.NOT_FOUND)
