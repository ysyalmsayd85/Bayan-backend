"""infrastructure/adapters/arxiv_adapter.py.

──────────────────────────────────────────────────────────────────────────────
arXiv Scraper Adapter — Nuclear-Fallback Edition.

... (جميع التعليقات الأصلية كما هي)
"""

from __future__ import annotations

import logging
import re
from typing import Final
from urllib.parse import quote_plus
from xml.etree.ElementTree import Element  # type annotation only (PEP 563)

# PHASE 2 FIX (B405/B314): defusedxml protects against XXE, billion-laughs,
# and external-entity attacks when parsing untrusted XML from arXiv.
# The Element/ElementTree types are still re-exported from xml.etree for
# the @type annotations in helper functions, but parsing goes through
# defusedxml.ElementTree.fromstring exclusively.
from defusedxml.ElementTree import ParseError as _ParseError
from defusedxml.ElementTree import fromstring as _safe_fromstring

from application.ports.external.scraper_port import ScraperPort
from infrastructure.adapters._scraper_base import BaseScraperAdapter, FetchResult
from shared.errors import AppError
from shared.result import Err, Ok, Result
from shared.text_normalize import clean_search_query

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Configuration
# ══════════════════════════════════════════════════════════════════════════════

_BASE_URL: Final[str] = "https://export.arxiv.org"
_QUERY_PATH: Final[str] = "/api/query"
_PDF_BASE: Final[str] = "https://arxiv.org/pdf"
_TIMEOUT: Final[float] = 20.0
_MAX_RESULTS: Final[int] = 25
_MAX_FILE_BYTES: Final[int] = 100 * 1024 * 1024  # papers are typically < 5 MB

_HEADERS_ARXIV: Final[dict[str, str]] = {
    "Accept": "application/atom+xml, application/xml, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://arxiv.org/",
}

# Atom 1.0 namespace map (arXiv conforms strictly)
_NS: Final[dict[str, str]] = {
    "atom": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
}

# Patterns for ID extraction
_ARXIV_ID_RE: Final[re.Pattern[str]] = re.compile(
    r"arxiv\.org/abs/(.+?)(?:v\d+)?$",
    re.IGNORECASE,
)

# Negative-keyword filter (downweights survey papers when not requested).
_NEGATIVE_KEYWORDS: Final[tuple[str, ...]] = (
    "survey",
    "review",
    "tutorial",
    "introduction to",
)


# ══════════════════════════════════════════════════════════════════════════════
# Pure helpers
# ══════════════════════════════════════════════════════════════════════════════


def _findtext(entry: Element, path: str, default: str = "") -> str:
    """Safe ``findtext`` that strips whitespace and tolerates missing nodes."""
    node = entry.find(path, _NS)
    if node is None or node.text is None:
        return default
    return node.text.strip()


def _extract_arxiv_id(entry: Element) -> str:
    """Extract the canonical arXiv ID from an ``<entry>``.

    Priority:
      1. ``<id>`` element body (``http://arxiv.org/abs/2301.00001v1``).
      2. Any ``<link href="…/abs/…">`` attribute.

    Returns an empty string when neither is available.
    """
    raw = _findtext(entry, "atom:id")
    if raw:
        m = _ARXIV_ID_RE.search(raw)
        if m:
            return m.group(1)
        # Fallback: trim the URL prefix manually
        if "/abs/" in raw:
            return raw.rsplit("/abs/", 1)[-1]

    for link in entry.findall("atom:link", _NS):
        href = link.attrib.get("href", "")
        if "/abs/" in href:
            m = _ARXIV_ID_RE.search(href)
            if m:
                return m.group(1)
            return href.rsplit("/abs/", 1)[-1]

    return ""


def _extract_pdf_url(entry: Element, arxiv_id: str) -> str:
    """Resolve the canonical PDF URL for an arXiv entry.

    Strategy:
      1. Use the ``<link title='pdf'>`` element if present.
      2. Fall back to any link containing ``/pdf/`` in its href.
      3. Construct the URL from the arXiv ID when nothing else exists.

    Always returns ``https://`` and ensures a ``.pdf`` suffix.
    """
    raw_url = ""

    for link in entry.findall("atom:link", _NS):
        if link.attrib.get("title") == "pdf":
            raw_url = link.attrib.get("href", "")
            break

    if not raw_url:
        for link in entry.findall("atom:link", _NS):
            href = link.attrib.get("href", "")
            if "/pdf/" in href:
                raw_url = href
                break

    if not raw_url and arxiv_id:
        raw_url = f"{_PDF_BASE}/{arxiv_id}"

    if not raw_url:
        return ""

    # Canonicalise
    raw_url = raw_url.replace("http://", "https://")
    if not raw_url.endswith(".pdf"):
        raw_url = f"{raw_url}.pdf"
    return raw_url


def _extract_authors(entry: Element) -> str:
    """Join author names into a single comma-separated string."""
    names: list[str] = []
    for author in entry.findall("atom:author", _NS):
        name = _findtext(author, "atom:name")
        if name:
            names.append(name)
    return ", ".join(names)


def _extract_year(entry: Element) -> str:
    """Extract the publication year from ``<published>`` (ISO 8601)."""
    published = _findtext(entry, "atom:published")
    if published and len(published) >= 4 and published[:4].isdigit():
        return published[:4]
    return ""


def _build_search_query(query: str) -> str:
    """Compose an arXiv ``search_query`` argument.

    Uses the ``ti:`` (title) field with quoted phrase semantics to keep
    multi-word queries together — much more accurate than the default
    full-text ``all:`` search.
    """
    cleaned = re.sub(r'[":\\\(\)\[\]]', " ", query).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        return ""
    # arXiv's API uses ``+`` as the AND operator inside search_query.
    # quote_plus handles spaces correctly for both pieces.
    return f"ti:{quote_plus(cleaned)}"


def _calculate_score(result_title: str, target_title: str) -> int:
    """Compute a 0-100 match score; same shape as sister adapters."""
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

    folded_result = result_title.lower()
    folded_target = target_title.lower()
    if any(neg in folded_result for neg in _NEGATIVE_KEYWORDS) and not any(
        neg in folded_target for neg in _NEGATIVE_KEYWORDS
    ):
        return -30  # mild penalty — surveys are sometimes wanted

    return 0


# ══════════════════════════════════════════════════════════════════════════════
# Adapter
# ══════════════════════════════════════════════════════════════════════════════


class ArxivAdapter(BaseScraperAdapter, ScraperPort):
    """Async scraper adapter for arXiv (English scientific papers).

    Parameters
    ----------
    ──────────
    base_url:
        Override the canonical API host.
    timeout_seconds:
        Per-request timeout for standard mode.
    max_results:
        Cap entries per query.
    max_download_bytes:
        Size guard for PDFs (default 100 MB — papers are typically small).

    """

    source_name = "arxiv"

    def __init__(
        self,
        *,
        base_url: str = _BASE_URL,
        timeout_seconds: float = _TIMEOUT,
        max_results: int = _MAX_RESULTS,
        max_download_bytes: int = _MAX_FILE_BYTES,
    ) -> None:
        """Initialize the arXiv adapter."""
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
        # PHASE 2 FIX: base class returns MutableMapping; we need dict[str, str]
        # to satisfy our declared return type — wrap defensively.
        base: dict[str, str] = dict(super()._default_headers())
        base.update(_HEADERS_ARXIV)
        return base

    # ══════════════════════════════════════════════════════════════════════
    # ScraperPort implementation
    # ══════════════════════════════════════════════════════════════════════

    async def search_books(
        self,
        query: str,
        language: str = "ar",
    ) -> Result[list[dict], AppError]:
        """Search arXiv.

        arXiv is **English-only** by content.  When the caller requests
        ``language="ar"`` we still execute the query (scientific titles
        often contain Latin terms even in Arabic contexts) but the
        results carry ``language="en"`` and will be filtered out
        upstream if a strict Arabic-only post-filter is applied.
        """
        if not query or not query.strip():
            return Ok([])

        search_query = _build_search_query(query)
        if not search_query:
            return Ok([])

        params: dict[str, str | int] = {
            "search_query": search_query,
            "max_results": self._max_results,
            "sortBy": "relevance",
            "sortOrder": "descending",
        }

        url = f"{self._base_url}{_QUERY_PATH}"
        logger.info("[%s] search query=%r (lang=%s)", self.source_name, query, language)

        fetch_result = await self._safe_get(url, params=params)
        if fetch_result.is_err():
            return Err(fetch_result.unwrap_err())

        fetched: FetchResult = fetch_result.unwrap()
        return self._parse_atom_feed(fetched.text, query)

    async def download_book(self, external_id: str) -> Result[bytes, AppError]:
        """Download the canonical PDF for an arXiv ID."""
        if not external_id or not external_id.strip():
            return Err(AppError.INVALID_ARGUMENT)

        arxiv_id = external_id.strip()

        # Strip any pre-existing ``v<n>`` version suffix and normalise.
        # arXiv accepts both versioned and unversioned IDs on the PDF
        # endpoint; we keep the version when the caller supplied one.
        pdf_url = f"{_PDF_BASE}/{arxiv_id}.pdf"
        logger.info("[%s] downloading %s", self.source_name, pdf_url)

        return await self._safe_download(pdf_url)

    # ══════════════════════════════════════════════════════════════════════
    # Internal: Atom-feed parsing
    # ══════════════════════════════════════════════════════════════════════

    def _parse_atom_feed(
        self,
        xml_text: str,
        query: str,
    ) -> Result[list[dict], AppError]:
        """Parse the arXiv Atom XML feed into a list of book dicts."""
        try:
            # PHASE 2 FIX: use defusedxml's safe fromstring
            root = _safe_fromstring(xml_text)
        except _ParseError as exc:
            logger.warning("[%s] XML parse error: %s", self.source_name, exc)
            return Err(AppError.PARSE_ERROR)

        entries = root.findall("atom:entry", _NS)
        if not entries:
            return Ok([])

        results: list[dict] = []
        for entry in entries:
            book = self._parse_entry(entry, query)
            if book is not None:
                results.append(book)

        # Sort by score desc — arXiv's own relevance ordering acts as a tiebreaker
        results.sort(key=lambda r: r.get("score", 0), reverse=True)
        logger.info(
            "[%s] %d entry(ies) parsed for query=%r",
            self.source_name,
            len(results),
            query,
        )
        return Ok(results)

    def _parse_entry(
        self,
        entry: Element,
        query: str,
    ) -> dict | None:
        """Translate one ``<entry>`` into the canonical dict shape."""
        try:
            arxiv_id = _extract_arxiv_id(entry)
            if not arxiv_id:
                return None

            title = _findtext(entry, "atom:title")
            # arXiv often wraps titles across lines; collapse to a single space.
            title = re.sub(r"\s+", " ", title).strip()
            if not title:
                return None

            author = _extract_authors(entry)
            year = _extract_year(entry)
            pdf_url = _extract_pdf_url(entry, arxiv_id)
            abstract = _findtext(entry, "atom:summary")
            score = _calculate_score(title, query)

            return {
                "external_id": arxiv_id,
                "title": title,
                "author": author,
                "year": year,
                "extension": "pdf",
                "size_bytes": 0,
                "language": "en",
                "cover_url": None,
                "abstract": abstract[:500] if abstract else "",
                "download_url": pdf_url,
                "source": self.source_name,
                "score": score,
            }
        except OSError as exc:
            logger.warning("[%s] entry parse skipped — %s", self.source_name, exc)
            return None
