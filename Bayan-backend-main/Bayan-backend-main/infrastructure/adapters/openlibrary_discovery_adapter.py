"""infrastructure/adapters/openlibrary_discovery_adapter.py.

──────────────────────────────────────────────────────────────────────────────
OpenLibrary Discovery Adapter — Balanced Scoring Edition.

PURPOSE
───────
Implements :class:`DiscoveryPort` by querying OpenLibrary's free
``/subjects/<subject>.json`` endpoint and applying the **balanced
scoring algorithm** ported verbatim from legacy
``discovery__1_.py::calculate_book_score``.

SCORING ALGORITHM (PRESERVED FROM LEGACY)
─────────────────────────────────────────
The score is the sum of weighted signals:

  • **Blacklist (-100)** — titles containing "summary", "notes",
    "review", "abstract", "brief", "quick review", "موجز",
    or "ملخص" are eliminated up-front.

  • **Edition count (× 0.5, capped at 5.0)** — works with many editions
    are more canonical and trustworthy.

  • **Recency boost**
      - pub_year ≥ 2020  → +3.0
      - pub_year ≥ 2010  → +2.0

  • **Tech penalty**
      - Technical categories (41 = network security, 42 = programming)
        with pub_year < 2010  → -2.0
      (Tech books age much faster than humanities books.)

  • **Language balance**
      - "ara" in languages  → +2.0   (boost Arabic content)
      - "eng" in languages  → +1.0   (default for English)

  • **Pro-grade keywords (+3.0 each match)**
      handbook, guide, manual, mastering, architecture, دليل, موسوعة

  • **"Introduction" penalty (-1.0)**
      Introductory books are typically lower-tier references.

  A book scoring **≥ 4.0** (the default ``min_score``) is considered
  worth queueing for harvest.

CLEAN-ARCHITECTURE NOTES
────────────────────────
* OpenLibrary does not sit behind Cloudflare, so we use a plain
  :class:`httpx.AsyncClient` rather than the heavier
  :class:`BaseScraperAdapter`.
* Rate-limit handling is built in: HTTP 429 triggers exponential
  back-off (2 ⁿ × 10 s) for up to 3 attempts before returning
  ``Err(AppError.RATE_LIMITED)``.
* Returns ``Result[T, AppError]`` exclusively; no exceptions cross
  the port boundary.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import Any, Final

import httpx

from application.ports.external.discovery_port import (
    DiscoveredBook,
    DiscoveryPort,
)
from shared.errors import AppError
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Configuration
# ══════════════════════════════════════════════════════════════════════════════

_BASE_URL: Final[str] = "https://openlibrary.org"
_SUBJECT_PATH: Final[str] = "/subjects"
_TIMEOUT: Final[float] = 30.0
_RATE_LIMIT_RETRIES: Final[int] = 3

_HEADERS: Final[dict[str, str]] = {
    "User-Agent": ("Mozilla/5.0 (compatible; ZamzamLibraryBot/1.0; +https://t.me/zamzam_library)"),
    "Accept": "application/json",
    "Accept-Language": "en-US,en;q=0.9,ar;q=0.8",
}

# ── Blacklist (eliminates summary/review/notes books from discovery) ─────────
_BLACKLIST: Final[tuple[str, ...]] = (
    "summary",
    "notes",
    "review",
    "brief",
    "abstract",
    "quick review",
    "موجز",
    "ملخص",
)

# ── Pro-grade reference keywords (boost score) ───────────────────────────────
_PRO_KEYWORDS: Final[tuple[str, ...]] = (
    "handbook",
    "guide",
    "manual",
    "mastering",
    "architecture",
    "دليل",
    "موسوعة",
)

# ── Technical categories receive a penalty for outdated books ────────────────
_TECH_CATEGORY_IDS: Final[frozenset[int]] = frozenset({41, 42})
_TECH_RECENCY_CUTOFF: Final[int] = 2010

# ── Sentinel for missing author ──────────────────────────────────────────────
_UNKNOWN_AUTHOR: Final[str] = "غير معروف"


# ══════════════════════════════════════════════════════════════════════════════
# Pure helpers (no I/O — easily unit-tested)
# ══════════════════════════════════════════════════════════════════════════════


def _calculate_score(
    work: Mapping[str, Any],
    category_id: int,
) -> float:
    """Compute the balanced quality score for one OpenLibrary work.

    Ported verbatim from legacy
    ``discovery__1_.py::calculate_book_score`` with one structural
    refactor: returns a single ``float`` value; the score is composed
    additively from independent signals.

    Returns ``-100.0`` for any blacklisted title — the caller treats
    this as an outright rejection.
    """
    title = str(work.get("title", "")).lower()
    if not title:
        return 0.0

    if any(word in title for word in _BLACKLIST):
        return -100.0

    score: float = 0.0

    # 1) Edition count (popularity proxy) — capped at 5.0
    editions = int(work.get("edition_count", 0) or 0)
    score += min(editions * 0.5, 5.0)

    # 2) Recency
    pub_year_raw = work.get("first_publish_year")
    pub_year: int | None = (
        int(pub_year_raw) if isinstance(pub_year_raw, (int, str)) and str(pub_year_raw).isdigit() else None
    )
    if pub_year is not None:
        if pub_year >= 2020:
            score += 3.0
        elif pub_year >= 2010:
            score += 2.0
        # Tech penalty for outdated technical books
        if category_id in _TECH_CATEGORY_IDS and pub_year < _TECH_RECENCY_CUTOFF:
            score -= 2.0

    # 3) Language balance
    languages_str = str(work.get("languages", [])).lower()
    if "ara" in languages_str:
        score += 2.0
    elif "eng" in languages_str:
        score += 1.0

    # 4) Pro-grade keywords
    if any(kw in title for kw in _PRO_KEYWORDS):
        score += 3.0

    # 5) Introduction penalty (also handles Arabic)
    if "introduction" in title or "مقدمة" in title:
        score -= 1.0

    return score


def _extract_languages(work: Mapping[str, Any]) -> tuple[str, ...]:
    """Best-effort extraction of ISO 639-3 language codes."""
    raw = work.get("languages")
    if not isinstance(raw, list):
        return ()
    codes: list[str] = []
    for entry in raw:
        if isinstance(entry, dict):
            key = entry.get("key", "")
            if isinstance(key, str) and key.startswith("/languages/"):
                codes.append(key.rsplit("/", 1)[-1])
        elif isinstance(entry, str):
            codes.append(entry.strip())
    return tuple(codes)


def _extract_first_author(work: Mapping[str, Any]) -> str:
    """Return the name of the first listed author, or the sentinel."""
    raw = work.get("authors")
    if not isinstance(raw, list) or not raw:
        return _UNKNOWN_AUTHOR
    first = raw[0]
    if isinstance(first, dict):
        name = first.get("name")
        if isinstance(name, str) and name.strip():
            return name.strip()
    return _UNKNOWN_AUTHOR


def _work_to_discovered(
    work: Mapping[str, Any],
    score: float,
    subject: str,
    category_id: int,
) -> DiscoveredBook | None:
    """Translate one OpenLibrary work envelope into a :class:`DiscoveredBook`.

    Returns ``None`` when essential fields (title) are missing.
    """
    title_raw = work.get("title")
    if not isinstance(title_raw, str) or not title_raw.strip():
        return None

    pub_year_raw = work.get("first_publish_year")
    pub_year: int | None = None
    if isinstance(pub_year_raw, int):
        pub_year = pub_year_raw
    elif isinstance(pub_year_raw, str) and pub_year_raw.isdigit():
        pub_year = int(pub_year_raw)

    work_key_raw = work.get("key")
    work_key: str | None = work_key_raw if isinstance(work_key_raw, str) else None

    return DiscoveredBook(
        title=title_raw.strip(),
        author=_extract_first_author(work),
        work_key=work_key,
        pub_year=pub_year,
        score=score,
        languages=_extract_languages(work),
        subject=subject,
        category_id=category_id,
    )


# ══════════════════════════════════════════════════════════════════════════════
# Adapter
# ══════════════════════════════════════════════════════════════════════════════


class OpenLibraryDiscoveryAdapter(DiscoveryPort):
    """OpenLibrary subjects-API client implementing :class:`DiscoveryPort`.

    Parameters
    ----------
    ──────────
    base_url:
        Override the canonical URL (test injection).
    timeout_seconds:
        Per-call timeout for HTTP requests.
    rate_limit_retries:
        Maximum retry attempts on HTTP 429 before giving up.  Each
        retry waits ``(attempt + 1) × 10`` seconds (linear back-off,
        same as legacy).
    inter_call_delay_seconds:
        Polite delay before every HTTP call (legacy: 2 s).  Prevents
        accidentally hammering OpenLibrary during the producer phase.

    """

    def __init__(
        self,
        *,
        base_url: str = _BASE_URL,
        timeout_seconds: float = _TIMEOUT,
        rate_limit_retries: int = _RATE_LIMIT_RETRIES,
        inter_call_delay_seconds: float = 2.0,
    ) -> None:
        """Initialize the OpenLibrary discovery adapter."""
        self._base = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._rate_limit_retries = rate_limit_retries
        self._inter_call_delay = inter_call_delay_seconds

        # Reused across requests for connection pooling.
        self._client: httpx.AsyncClient | None = None

    # ──────────────────────────────────────────────────────────────────────
    # Lifecycle
    # ──────────────────────────────────────────────────────────────────────

    def _http_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                headers=_HEADERS,
                follow_redirects=True,
                timeout=httpx.Timeout(self._timeout),
                http2=True,
            )
        return self._client

    async def aclose(self) -> None:
        """Close the underlying HTTP client."""
        if self._client is not None and not self._client.is_closed:
            try:
                await self._client.aclose()
            except OSError as exc:
                logger.debug("[OpenLibrary] aclose error: %s", exc)
            finally:
                self._client = None

    # ══════════════════════════════════════════════════════════════════════
    # DiscoveryPort implementation
    # ══════════════════════════════════════════════════════════════════════

    async def discover_subject(
        self,
        *,
        subject: str,
        category_id: int,
        limit: int = 50,
        offset: int = 0,
        min_score: float = 4.0,
    ) -> Result[list[DiscoveredBook], AppError]:
        """Fetch a page of books for *subject* and filter by *min_score*."""
        # ── Input validation ──────────────────────────────────────────────
        if not subject or not subject.strip():
            return Err(AppError.INVALID_ARGUMENT)
        if limit <= 0 or offset < 0:
            return Err(AppError.INVALID_ARGUMENT)

        # ── Polite inter-call delay (legacy: 2 s) ─────────────────────────
        if self._inter_call_delay > 0:
            await asyncio.sleep(self._inter_call_delay)

        url = f"{self._base}{_SUBJECT_PATH}/{subject.strip().lower()}.json"
        params = {"limit": limit, "offset": offset}

        logger.info(
            "[OpenLibrary] discover subject=%r cat=%d limit=%d offset=%d",
            subject,
            category_id,
            limit,
            offset,
        )

        # ── Retry loop for 429 ────────────────────────────────────────────
        for attempt in range(self._rate_limit_retries):
            fetched = await self._fetch_once(url, params)

            if fetched.is_ok():
                works = fetched.unwrap()
                discovered = self._filter_and_score(
                    works,
                    subject=subject,
                    category_id=category_id,
                    min_score=min_score,
                )
                logger.info(
                    "[OpenLibrary] subject=%r raw=%d scored=%d",
                    subject,
                    len(works),
                    len(discovered),
                )
                return Ok(discovered)

            err = fetched.unwrap_err()
            if err == AppError.RATE_LIMITED and attempt < self._rate_limit_retries - 1:
                wait = (attempt + 1) * 10
                logger.warning(
                    "[OpenLibrary] HTTP 429 — backing off %ds (attempt %d/%d)",
                    wait,
                    attempt + 1,
                    self._rate_limit_retries,
                )
                await asyncio.sleep(wait)
                continue

            # Non-retryable or last retry exhausted
            return Err(err)

        # All retries exhausted
        return Err(AppError.RATE_LIMITED)

    # ══════════════════════════════════════════════════════════════════════
    # Internal helpers
    # ══════════════════════════════════════════════════════════════════════

    async def _fetch_once(
        self,
        url: str,
        params: Mapping[str, Any],
    ) -> Result[list[dict[str, Any]], AppError]:
        """Issue one HTTP GET and return the ``works`` list on success."""
        try:
            resp = await asyncio.wait_for(
                self._http_client().get(url, params=dict(params)),
                timeout=self._timeout,
            )
        except TimeoutError:
            logger.info("[OpenLibrary] timeout for %s", url)
            return Err(AppError.UNAVAILABLE)
        except httpx.HTTPError as exc:
            logger.info("[OpenLibrary] HTTP error: %s", exc)
            return Err(AppError.UNAVAILABLE)

        if resp.status_code == 429:
            return Err(AppError.RATE_LIMITED)
        if resp.status_code == 404:
            return Err(AppError.NOT_FOUND)
        if resp.status_code >= 500:
            return Err(AppError.UNAVAILABLE)
        if resp.status_code >= 400:
            return Err(AppError.EXTERNAL_ERROR)

        try:
            body = resp.json()
        except (ValueError, TypeError) as exc:
            logger.warning("[OpenLibrary] JSON decode error: %s", exc)
            return Err(AppError.PARSE_ERROR)

        if not isinstance(body, dict):
            return Err(AppError.PARSE_ERROR)

        works = body.get("works", [])
        if not isinstance(works, list):
            return Err(AppError.PARSE_ERROR)

        # Filter to dicts only (defensive)
        return Ok([w for w in works if isinstance(w, dict)])

    @staticmethod
    def _filter_and_score(
        works: list[dict[str, Any]],
        *,
        subject: str,
        category_id: int,
        min_score: float,
    ) -> list[DiscoveredBook]:
        """Score every work, drop sub-threshold ones, sort by score DESC."""
        keepers: list[DiscoveredBook] = []
        for work in works:
            score = _calculate_score(work, category_id)
            if score < min_score:
                continue
            book = _work_to_discovered(
                work,
                score=score,
                subject=subject,
                category_id=category_id,
            )
            if book is not None:
                keepers.append(book)

        keepers.sort(key=lambda b: b.score, reverse=True)
        return keepers
