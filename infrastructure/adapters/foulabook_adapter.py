"""infrastructure/adapters/foulabook_adapter.py.

──────────────────────────────────────────────────────────────────────────────
Foulabook Scraper Adapter — Nuclear-Fallback Edition.

ABOUT THE SOURCE
────────────────
Foulabook (https://foulabook.com) is one of the few Arabic-first
public book repositories with a clean download flow and broad
catalogue.  It ranks #3 in the legacy ``scraper_manager.PRIORITY_SOURCES``
after Archive.org and Libgen — but with Nuclear Fallback it's now
just as reliable as the priority sources.

THREE-STEP DOWNLOAD FLOW
────────────────────────
Foulabook does *not* expose a direct file URL on the search page.
Resolving the final PDF takes three sequential HTTP hops:

::

    Step 1.  /ar/search?q=<query>
              └─►  picks up   <a href="/book/<slug>">  cards
    Step 2.  /book/<slug>
              └─►  picks up   <a href="/download/<slug>">
    Step 3.  /download/<slug>
              └─►  picks up   <a href="…final.pdf">  ← actual file

To keep ``search_books`` fast, only **Step 1** runs during search;
Steps 2 and 3 fire inside ``download_book`` when the user actually
requests the file.  This avoids ``O(3·N)`` requests per search and
preserves bandwidth.

LEGACY IMPROVEMENTS
───────────────────
* The legacy ``foulabook.py::hunt`` returned only the first card and a
  hard-coded ``score=85``.  This adapter returns **every** card with a
  real scored title match, letting :class:`HarvestBookUseCase` pick the
  best.
* Nuclear Fallback baked in via :class:`BaseScraperAdapter` — Foulabook
  occasionally trips Cloudflare under traffic spikes.
* External-ID format documented: ``<slug>`` (everything after
  ``/book/``).  The use case stores it verbatim and round-trips it to
  :meth:`download_book` unchanged.

CLEAN ARCHITECTURE COMPLIANCE
─────────────────────────────
* Implements :class:`ScraperPort` Protocol.
* Returns ``Result[T, AppError]``; no exceptions cross the port.
* Zero dependencies on Application or Domain layers.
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
from shared.text_normalize import clean_search_query, fold_arabic

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Configuration
# ══════════════════════════════════════════════════════════════════════════════

_BASE_URL: Final[str] = "https://foulabook.com"
_SEARCH_PATH: Final[str] = "/ar/search"
_TIMEOUT: Final[float] = 20.0
_MAX_FILE_BYTES: Final[int] = 200 * 1024 * 1024

_HEADERS_FOULA: Final[dict[str, str]] = {
    "Accept-Language": "ar-SA,ar;q=0.9,en;q=0.8",
    "Referer": "https://foulabook.com/",
}

# Negative-keyword filter — Foulabook has many "ملخص" entries.
_NEGATIVE_KEYWORDS: Final[tuple[str, ...]] = (
    "ملخص",
    "مراجعة",
    "نبذة",
    "موجز",
    "شرح",
    "summary",
    "review",
    "abstract",
)
# أضف هذا الثابت في أعلى الملف
_HEADERS_ANNAS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}
# Patterns
_BOOK_SLUG_RE: Final[re.Pattern[str]] = re.compile(r"/book/([^/?#]+)")
_DOWNLOAD_HREF_RE: Final[re.Pattern[str]] = re.compile(r"/download/", re.IGNORECASE)
_PDF_TAIL_RE: Final[re.Pattern[str]] = re.compile(r"\.pdf(\?.*)?$", re.IGNORECASE)


# ══════════════════════════════════════════════════════════════════════════════
# Pure helpers
# ══════════════════════════════════════════════════════════════════════════════


def _clean(tag: Tag | None) -> str:
    """Return stripped text from a BeautifulSoup tag, or empty string."""
    return tag.get_text(separator=" ", strip=True) if tag else ""


def _extract_slug(href: str) -> str:
    """Extract the book slug from a Foulabook ``/book/<slug>`` URL."""
    if not href:
        return ""
    m = _BOOK_SLUG_RE.search(href)
    return m.group(1) if m else ""


def _absolute_url(href: str, base: str) -> str:
    """Return an absolute URL (no-op when already absolute)."""
    if not href:
        return ""
    if href.startswith("http://") or href.startswith("https://"):
        return href
    return urljoin(base, href)


def _calculate_score(result_title: str, target_title: str) -> int:
    """Compute a 0-100 match score for *result_title* vs *target_title*.

    Mirror of the algorithm used by sister adapters — exact / substring /
    word-overlap / negative-keyword.  Documented in
    ``infrastructure/adapters/libgen_adapter.py::_calculate_score``.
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


# ══════════════════════════════════════════════════════════════════════════════
# Adapter
# ══════════════════════════════════════════════════════════════════════════════


class FoulaBookAdapter(BaseScraperAdapter, ScraperPort):
    """Async scraper adapter for Foulabook (Arabic-first).

    Parameters
    ----------
    ──────────
    base_url:
        Override the canonical URL.
    timeout_seconds:
        Per-request timeout for standard mode (nuclear doubles it).
    max_download_bytes:
        Size guard for downloads.

    """

    source_name = "foulabook"

    def __init__(
        self,
        *,
        base_url: str = _BASE_URL,
        timeout_seconds: float = _TIMEOUT,
        max_download_bytes: int = _MAX_FILE_BYTES,
    ) -> None:
        """Initialize the Foulabook adapter."""
        super().__init__(
            timeout=timeout_seconds,
            max_download_bytes=max_download_bytes,
        )
        self._base = base_url.rstrip("/")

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
        """Search Foulabook — Arabic-only by site design.

        When *language* is not Arabic we still allow the call (Foulabook
        occasionally indexes Arabic translations of English titles), but
        the relevance is typically lower.
        """
        if not query or not query.strip():
            return Ok([])

        encoded = quote_plus(query.strip())
        url = f"{self._base}{_SEARCH_PATH}?q={encoded}"
        logger.info("[%s] GET %s", self.source_name, url)

        fetch_result = await self._safe_get(url)
        if fetch_result.is_err():
            return Err(fetch_result.unwrap_err())

        fetched: FetchResult = fetch_result.unwrap()
        return self._parse_search_results(fetched.text, query)

    async def download_book(self, external_id: str) -> Result[bytes, AppError]:
        """Resolve the final PDF for ``external_id`` (a book slug) and fetch it.

        Performs Steps 2 and 3 of the three-step flow described at the
        top of this module.
        """
        if not external_id or not external_id.strip():
            return Err(AppError.INVALID_ARGUMENT)

        slug = external_id.strip()
        book_url = f"{self._base}/book/{slug}"

        # Step 2: book detail page → /download/<slug>
        download_page_url = await self._resolve_download_page(book_url)
        if download_page_url.is_err():
            return Err(download_page_url.unwrap_err())

        # Step 3: download page → final .pdf URL
        final_url = await self._resolve_final_file_url(download_page_url.unwrap())
        if final_url.is_err():
            return Err(final_url.unwrap_err())

        return await self._safe_download(final_url.unwrap())

    # ══════════════════════════════════════════════════════════════════════
    # Internal: search-page parsing
    # ══════════════════════════════════════════════════════════════════════

    def _parse_search_results(
        self,
        html: str,
        query: str,
    ) -> Result[list[dict], AppError]:
        """Parse Foulabook search HTML into a list of book dicts."""
        try:
            soup = BeautifulSoup(html, "html.parser")
        except OSError as exc:
            logger.error("[%s] HTML parse error: %s", self.source_name, exc)
            return Err(AppError.PARSE_ERROR)

        # Primary selector: ``div.book-card a[href*='/book/']``
        # Defensive fallback: any anchor pointing to ``/book/<slug>``
        anchors: list[Tag] = list(soup.select("div.book-card a[href*='/book/']"))
        if not anchors:
            anchors = [
                a for a in soup.find_all("a", href=True) if isinstance(a.get("href"), str) and "/book/" in a["href"]
            ]

        results: list[dict] = []
        seen_slugs: set[str] = set()

        for a in anchors:
            book = self._parse_card(a, query)
            if book is None:
                continue
            if book["external_id"] in seen_slugs:
                continue
            seen_slugs.add(book["external_id"])
            results.append(book)

        # Sort by score desc — best matches first
        results.sort(key=lambda r: r.get("score", 0), reverse=True)
        logger.info(
            "[%s] %d unique result(s) for query=%r",
            self.source_name,
            len(results),
            query,
        )
        return Ok(results)

    def _parse_card(self, a_tag: Tag, query: str) -> dict | None:
        """Parse one Foulabook book card into the canonical dict shape."""
        try:
            href = a_tag.get("href", "")
            if not isinstance(href, str):
                return None

            slug = _extract_slug(href)
            if not slug:
                return None

            # Title sources, in order of preference:
            #   1. <h3> / <h4> / <h5> children of the card
            #   2. anchor's ``title`` attribute
            #   3. anchor's stripped text
            title = ""
            card_root: Tag | None = a_tag.find_parent("div", class_="book-card") or a_tag
            for heading_tag in ("h3", "h4", "h5", "h2"):
                heading = card_root.find(heading_tag) if card_root else None
                if heading is not None:
                    title = _clean(heading)
                    if title:
                        break
            if not title:
                title_attr = a_tag.get("title")
                if isinstance(title_attr, str) and title_attr.strip():
                    title = title_attr.strip()
            if not title:
                title = _clean(a_tag)[:120]

            if not title:
                return None

            # Author: optional, usually inside the same card under a
            # ``.author`` / ``.book-author`` element.
            author = ""
            if card_root is not None:
                for sel in (".book-author", ".author", "p.author"):
                    node = card_root.select_one(sel)
                    if node is not None:
                        author = _clean(node)
                        if author:
                            break

            # Cover image
            cover_url: str | None = None
            if card_root is not None:
                img = card_root.find("img")
                if img is not None:
                    src = img.get("src") or img.get("data-src")
                    if isinstance(src, str) and src:
                        cover_url = _absolute_url(src, self._base)

            book_url = _absolute_url(href, self._base)
            score = _calculate_score(title, query)

            return {
                "external_id": slug,
                "title": title,
                "author": author,
                "year": "",
                "extension": "pdf",  # Foulabook serves PDFs almost exclusively
                "size_bytes": 0,  # unknown until download step
                "language": "ar",
                "cover_url": cover_url,
                "md5": "",
                "download_url": book_url,  # detail URL; final URL resolved on download
                "source": self.source_name,
                "score": score,
            }
        except OSError as exc:
            logger.warning("[%s] card parse skipped — %s", self.source_name, exc)
            return None

    # ══════════════════════════════════════════════════════════════════════
    # Internal: download-flow resolvers
    # ══════════════════════════════════════════════════════════════════════

    async def _resolve_download_page(
        self,
        book_url: str,
    ) -> Result[str, AppError]:
        """Step 2: visit the book detail page; return the /download URL."""
        fetch_result = await self._safe_get(book_url)
        if fetch_result.is_err():
            return Err(fetch_result.unwrap_err())

        try:
            soup = BeautifulSoup(fetch_result.unwrap().text, "html.parser")
        except OSError:
            return Err(AppError.PARSE_ERROR)

        anchor = soup.find("a", href=_DOWNLOAD_HREF_RE)
        if anchor is None:
            logger.info(
                "[%s] no /download/ link on book page %s",
                self.source_name,
                book_url,
            )
            return Err(AppError.NOT_FOUND)

        href = anchor.get("href", "")
        if not isinstance(href, str) or not href:
            return Err(AppError.NOT_FOUND)

        return Ok(_absolute_url(href, self._base))

    async def _resolve_final_file_url(
        self,
        download_page_url: str,
    ) -> Result[str, AppError]:
        """Step 3: visit the /download page; return the direct file URL."""
        fetch_result = await self._safe_get(download_page_url)
        if fetch_result.is_err():
            return Err(fetch_result.unwrap_err())

        try:
            soup = BeautifulSoup(fetch_result.unwrap().text, "html.parser")
        except OSError:
            return Err(AppError.PARSE_ERROR)

        # Strategy 1: anchor whose href ends in .pdf
        anchor = soup.find("a", href=_PDF_TAIL_RE)

        # Strategy 2 (fallback): any anchor with download-like text
        if anchor is None:
            for a in soup.find_all("a", href=True):
                txt = _clean(a).lower()
                if "تحميل" in txt or "download" in txt:
                    anchor = a
                    break

        if anchor is None:
            logger.info(
                "[%s] no final file link on download page %s",
                self.source_name,
                download_page_url,
            )
            return Err(AppError.NOT_FOUND)

        href = anchor.get("href", "")
        if not isinstance(href, str) or not href:
            return Err(AppError.NOT_FOUND)

        return Ok(_absolute_url(href, self._base))
