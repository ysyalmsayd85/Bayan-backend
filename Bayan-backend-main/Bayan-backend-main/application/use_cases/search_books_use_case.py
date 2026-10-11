"""Use Case: Search Books.

application/use_cases/search_books_use_case.py
──────────────────────────────────────────────────────────────────────────────

Phase 1 — Local-Only Fast Search
─────────────────────────────────
Internet scraping during live chat is STRICTLY FORBIDDEN for Phase 1.
This use-case ONLY queries the local ``BookRepo``.  Sub-second response
times are guaranteed because every result comes from the local DB.

If the local search returns zero results the use-case returns an empty
``SearchBooksOutput(books=[], from_scraper=False)``.  The CALLER
(``chat_handler``) is responsible for offering the "📬 إرسال الحصادة للبحث"
fallback button — that concern does not belong here.

Phase 6 Architectural Changes
──────────────────────────────
C-1  — Zero infrastructure imports; depends only on BookRepo and CachePort
        port interfaces.

C-4  — All Result access uses isinstance(…, Ok/Err) + .unwrap() /
        .unwrap_err(). Zero .value accesses remain. Two mypy errors resolved:
        search_books_use_case.py:184 "Err[Any] has no attribute .value"
        search_books_use_case.py:192 "Result[Paginated[Book], …] has no .value"

C-9 / B110 — _score_book contained a broad ``except Exception`` guard that
        Bandit flags as B110 (try/except/pass equivalent — swallows
        MemoryError, SystemExit, KeyboardInterrupt alongside the legitimate
        AttributeError we actually want). Fixed by:
        (a) narrowing to ``except AttributeError`` for None/missing added_at,
        (b) adding ``except (TypeError, ValueError)`` for arithmetic failure,
        (c) logging at WARNING level so production anomalies are visible.

DRY / DC-Cluster 12 — Local ``_normalise`` removed entirely. All query text
        normalisation now delegates to ``shared.text_normalize`` helpers:
        ``clean_search_query`` for pre-search sanitisation and ``fold_arabic``
        for case-insensitive title matching inside the scorer. Eliminates the
        DRY violation audited across chat_use_case, chat_handler, and here.

F841 (search_error) — Variable previously assigned but never used. Now
        it is captured via .unwrap_err(), included in the structured log
        entry AND returned via Err(search_error) so callers always receive
        a typed failure signal.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from application.dto.search_dto import SearchQueryDTO
from application.ports.external.cache_port import CachePort
from application.ports.external.quota_port import QuotaPort
from application.ports.external.search_port import SearchPort
from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.tenant_repo import TenantRepo
from application.use_cases.decorators import enforce_quota
from domain.entities.book import Book
from shared.errors import AppError
from shared.ids import BookId, TenantId
from shared.result import Err, Ok, Result
from shared.scoring_weights import (
    MIN_WORD_LENGTH,
    TITLE_EXACT_MATCH,
    TITLE_PARTIAL_MATCH,
    WEIGHT_DOWNLOADS,
    WEIGHT_FRESHNESS,
    WEIGHT_VIEWS,
)

# DRY fix: delegate ALL normalisation to the canonical shared helpers.
# Resolves the DRY violation between chat_use_case._normalise,
# chat_handler._normalise, and the previously local _normalise here.
from shared.text_normalize import clean_search_query, fold_arabic

logger = logging.getLogger(__name__)

# ── Tuning constants ──────────────────────────────────────────────────────────

_MAX_CANDIDATES: int = 20

# Evaluated once at import-time — a process restart picks up a new year.
# Acceptable for this scoring heuristic; avoids datetime.now() on every call.
_CURRENT_YEAR: int = datetime.now(tz=UTC).year

# ── Search result caching ─────────────────────────────────────────────────────

_SEARCH_CACHE_TTL: int = 30  # seconds


def _book_to_dict(book: Book) -> dict[str, Any]:
    added = book.added_at.isoformat() if book.added_at else None
    return {
        "tenant_id": str(book.tenant_id),
        "id": int(book.id),
        "title": book.title,
        "author": book.author,
        "description": book.description,
        "tags": book.tags,
        "pub_year": book.pub_year,
        "category_id": book.category_id,
        "file_url": book.file_url,
        "file_id": book.file_id,
        "file_unique_id": book.file_unique_id,
        "file_size_mb": book.file_size_mb,
        "book_hash": book.book_hash,
        "work_key": book.work_key,
        "source_url": book.source_url,
        "views": book.views,
        "downloads": book.downloads,
        "added_at": added,
    }


def _book_from_dict(d: dict[str, Any]) -> Book:
    added = datetime.fromisoformat(d["added_at"]) if d.get("added_at") else datetime.now(UTC)
    return Book(
        tenant_id=TenantId(d["tenant_id"]),
        id=BookId(int(d["id"])),
        title=d["title"],
        author=d["author"],
        description=d.get("description", ""),
        tags=d.get("tags", ""),
        pub_year=d.get("pub_year"),
        category_id=d.get("category_id"),
        file_url=d.get("file_url"),
        file_id=d.get("file_id"),
        file_unique_id=d.get("file_unique_id"),
        file_size_mb=d.get("file_size_mb", 0.0),
        book_hash=d.get("book_hash", ""),
        work_key=d.get("work_key"),
        source_url=d.get("source_url"),
        views=d.get("views", 0),
        downloads=d.get("downloads", 0),
        added_at=added,
    )


# ══════════════════════════════════════════════════════════════════════════════
# Input DTO
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchBooksInput:
    """Everything the use-case needs from the caller.

    query            — raw user search string (may be Arabic, English, or mixed).
    user_id          — used for personalised ranking (optional, anonymous allowed).
    max_results      — page-size hint; defaults to 10.
    category_id      — optional category filter.
    language         — optional language filter.
    year_from        — optional minimum publication year.
    year_to          — optional maximum publication year.
    page             — page number (1-based).
    sort             — sort order.
    """

    query: str
    user_id: int | None = None
    max_results: int = 10
    category_id: str | None = None
    language: str | None = None
    year_from: int | None = None
    year_to: int | None = None
    page: int = 1
    sort: str = "relevance"


# ══════════════════════════════════════════════════════════════════════════════
# Output DTO
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchBooksOutput:
    """The ordered candidate list returned to the calling handler.

    books        — ranked list of domain ``Book`` entities (may be empty).
    from_scraper — always False in Phase 1 (no scraper calls are made).
    """

    books: list[Book]
    from_scraper: bool = False


# ══════════════════════════════════════════════════════════════════════════════
# Internal helpers
# ══════════════════════════════════════════════════════════════════════════════


def _score_book(query: str, book: Book) -> float:
    """Pure scoring function ported from legacy ``ai_librarian._rank_books``.

    C-9 / B110 Fix — Why the original was dangerous
    ─────────────────────────────────────────────────
    The original guard was::

        except Exception:
            logger.debug("Date parse error during book scoring")

    Bandit B110 flags this because ``except Exception`` is functionally
    identical to ``except BaseException`` for most crash scenarios — it
    catches MemoryError, RecursionError, and (in CPython) even some signals
    that arrive as exceptions. The ``logger.debug`` call adds insult to
    injury: the anomaly becomes invisible in production where DEBUG is off.

    The corrected approach uses two *narrow* guards:

    1. ``except AttributeError`` — the only realistic failure path:
       ``book.added_at`` is None (DB row has NULL) so ``.year`` raises
       AttributeError. This is a data-quality issue; we want to see it.

    2. ``except (TypeError, ValueError)`` — guards the arithmetic
       ``(_CURRENT_YEAR - added_year) * 0.05`` against a corrupt year
       value (e.g. a string that somehow survived ORM deserialisation).

    Both branches log at WARNING so anomalies surface in production.

    DRY Fix — Arabic normalisation
    ───────────────────────────────
    Title matching previously used bare ``.lower()`` which is not
    Arabic-aware: "أحمد" and "احمد" would not match even though they are
    orthographically equivalent. ``fold_arabic`` from shared.text_normalize
    applies canonical Arabic character folding (همزة, تاء مربوطة, etc.)
    before comparison, consistent with the rest of the scoring pipeline.

    Scoring dimensions
    ──────────────────
    +50   exact query substring found in title (fold_arabic-normalised)
    +20   ≥1 query word (len > 2) found in title
    +0.3  per download (popularity signal)
    +0.1  per view    (engagement signal)
    −0.05 per year since the book was added (freshness penalty)
    """
    score: float = 0.0

    # DRY fix: fold_arabic for consistent Arabic normalisation.
    q_norm = fold_arabic(query)
    title_norm = fold_arabic(book.title)

    if q_norm in title_norm:
        score += TITLE_EXACT_MATCH
    elif any(w in title_norm for w in q_norm.split() if len(w) > MIN_WORD_LENGTH):
        score += TITLE_PARTIAL_MATCH

    score += (book.downloads or 0) * WEIGHT_DOWNLOADS
    score += (book.views or 0) * WEIGHT_VIEWS

    # C-9 / B110 fix: two narrow guards; WARNING-level logging.
    try:
        added_year: int = book.added_at.year  # raises AttributeError if None
        score -= (_CURRENT_YEAR - added_year) * WEIGHT_FRESHNESS  # raises TypeError if corrupt
    except AttributeError:
        logger.warning(
            "[SearchBooks._score_book] book_id=%s has missing or non-datetime "
            "added_at (type=%s) — freshness penalty skipped.",
            getattr(book, "id", "unknown"),
            type(book.added_at).__name__,
        )
    except (TypeError, ValueError):
        logger.warning(
            "[SearchBooks._score_book] book_id=%s has invalid added_at.year=%r — freshness penalty skipped.",
            getattr(book, "id", "unknown"),
            getattr(book.added_at, "year", None),
        )

    return score


def _rank(query: str, books: list[Book]) -> list[Book]:
    """Return *books* sorted by descending relevance score."""
    return sorted(books, key=lambda b: _score_book(query, b), reverse=True)


def _cache_key(
    query: str,
    *,
    category_id: str | None,
    language: str | None,
    year_from: int | None,
    year_to: int | None,
    sort: str,
) -> str:
    """Build a cache key that distinguishes every search variant.

    P2-1 fix: the key includes the query text plus every filter and the sort
    order.  The old ``search:{query}`` key collapsed distinct (page/filter/sort)
    requests into one payload, serving a filtered/lookalike result for e.g.
    ``?page=2&genre=x``.  Page and max_results are deliberately EXCLUDED from
    the key — the cached value is the full ranked candidate list, of which any
    page is a deterministic slice.
    """
    return (
        f"search:{query}"
        f"|cat={category_id or ''}"
        f"|lang={language or ''}"
        f"|yf={year_from if year_from is not None else ''}"
        f"|yt={year_to if year_to is not None else ''}"
        f"|sort={sort}"
    )


def _page_slice(ranked: list[Book], page: int, page_size: int) -> list[Book]:
    """Return the *page* (1-based) slice of a fully ranked candidate list.

    The offset is clamped so a requested page beyond the available candidates
    yields an empty list rather than an out-of-range Python slice that would
    silently return the tail of the list.
    """
    page = max(1, page)
    page_size = max(1, page_size)
    start = (page - 1) * page_size
    if start >= len(ranked):
        return []
    return ranked[start : start + page_size]


# ══════════════════════════════════════════════════════════════════════════════
# Use Case
# ══════════════════════════════════════════════════════════════════════════════


@enforce_quota("api_calls", "api_rate_per_minute")
class SearchBooksUseCase:
    """Fast local book search against the authoritative ``BookRepo``.

    Phase 6 Compliance Summary
    ──────────────────────────
    • C-1  — Depends only on BookRepo and CachePort ports; zero infra imports.
    • C-4  — isinstance + .unwrap() / .unwrap_err() throughout; no .value.
    • C-9  — _score_book's broad except narrowed; WARNING logging added.
    • DRY  — Normalisation consolidated in shared.text_normalize.
    • F841 — search_error captured, logged, and propagated (no longer dead).

    Phase 1: no external scraper calls. Constructor does not accept a
    ``scraper`` argument — ``bootstrap.py`` must be updated accordingly.

    SaaS S4: quota enforcement via ``@enforce_quota``.

    Constructor signature
    ─────────────────────
    book_repo   — BookRepo port (local authoritative catalogue).
    cache       — CachePort (Redis-backed; reserved for future caching).
    quota_port  — QuotaPort for tier-based rate-limit enforcement.
    search_port — optional SearchPort (Elasticsearch behind
                  ``ELASTICSEARCH_HOSTS``).  When injected, unfiltered
                  free-text queries retrieve candidates from the search
                  engine (hydrated via ``book_repo.get_by_ids``) and fall
                  back to Postgres FTS when the engine is unavailable,
                  returns nothing, or the query carries filters.
    """

    def __init__(
        self,
        book_repo: BookRepo,
        cache: CachePort,
        quota_port: QuotaPort,
        tenant_repo: TenantRepo,
        search_port: SearchPort | None = None,
    ) -> None:
        """Inject the ports this use case depends on."""
        self._repo = book_repo
        self._cache = cache
        self._quota_port = quota_port
        self._tenant_repo = tenant_repo
        self._search_port = search_port

    async def _candidates_from_search_port(self, input_dto: SearchBooksInput, query: str) -> list[Book] | None:
        """Retrieve candidates via the injected SearchPort (Elasticsearch).

        Returns ``None`` to signal "fall back to the local repo search" —
        used when the engine raises, returns no hits, or the authoritative
        repo cannot hydrate the returned ids.  A non-empty list means the
        hits were successfully hydrated into full ``Book`` entities in the
        engine's own relevance order.
        """
        if self._search_port is None:
            return None
        page_size = max(_MAX_CANDIDATES, input_dto.max_results)
        try:
            hits = await self._search_port.search(query, page=1, page_size=page_size)
        except Exception as exc:
            logger.warning("[SearchBooks] search-port raised for query=%r — falling back to repo: %s", query, exc)
            return None
        if not hits:
            logger.info("[SearchBooks] search-port returned zero hits for query=%r — falling back to repo", query)
            return None

        ids = [BookId(h.book_id) for h in hits]
        fetched = await self._repo.get_by_ids(ids)
        if isinstance(fetched, Err):
            logger.warning(
                "[SearchBooks] could not hydrate search-port hits for query=%r (error=%s) — falling back to repo",
                query,
                fetched.unwrap_err(),
            )
            return None

        by_id = fetched.unwrap()
        ordered = [by_id[str(bid)] for bid in ids if str(bid) in by_id]
        if not ordered:
            logger.info("[SearchBooks] search-port hits missing from repo for query=%r — falling back to repo", query)
            return None
        logger.info(
            "[SearchBooks] search-port results=%d for query=%r (user_id=%s)",
            len(ordered),
            query,
            input_dto.user_id,
        )
        return ordered

    # ── Primary entry point ───────────────────────────────────────────────────

    async def __call__(self, input_dto: SearchBooksInput) -> Result[SearchBooksOutput, AppError]:
        """Run a fast local-only book search.

        Steps
        ─────
        1. Sanitise query via ``clean_search_query`` (handles Arabic folding,
           whitespace collapse, and minimum-length guard).
        2. Reject empty queries early with a typed Err(INVALID_INPUT).
        3. Retrieve up to _MAX_CANDIDATES candidates: via the injected
           SearchPort (Elasticsearch, hydrated from BookRepo) when configured
           for unfiltered queries, else via ``book_repo.search``.  On repo
           Err: capture search_error (F841 fix), log it, return Err.
        4. Rank results by relevance score using the corrected _score_book.
        5. Slice to max_results.
        6. Return Ok(SearchBooksOutput).

        An empty result set is a valid Ok response — the caller decides how
        to present the "no results" state to the user.
        """
        # ── Step 1: Sanitise query ────────────────────────────────────────────
        raw_query: str = (input_dto.query or "").strip()
        query: str = clean_search_query(raw_query)

        if not query:
            logger.debug(
                "[SearchBooks] empty query after sanitisation (raw=%r) — rejecting.",
                raw_query,
            )
            return Err(AppError.INVALID_INPUT)

        # ── Step 1.5: Check cache ─────────────────────────────────────────────
        # P2-1 fix: the cache key must include the filters and sort order, not
        # just the query text.  Previously `search:{query}` ignored page/filters/
        # sort, so `?page=2&genre=x` was served the same (filter-less, page-1)
        # payload as every other variant of the same keyword — a "result
        # lookalike".  The full ranked candidate list is cached once per
        # (query, filters, sort) tuple; individual pages are slices of it.
        cache_key = _cache_key(
            query,
            category_id=input_dto.category_id,
            language=input_dto.language,
            year_from=input_dto.year_from,
            year_to=input_dto.year_to,
            sort=input_dto.sort,
        )
        cache_hit = await self._cache.get(cache_key)
        if isinstance(cache_hit, Ok) and cache_hit.unwrap() is not None:
            try:
                cached_data = json.loads(cache_hit.unwrap())
                cached_books = [_book_from_dict(b) for b in cached_data.get("books", [])]
                paged = _page_slice(cached_books, input_dto.page, input_dto.max_results)
                logger.info(
                    "[SearchBooks] cache hit for query=%r key=%r (%d/%d books)",
                    query,
                    cache_key,
                    len(paged),
                    len(cached_books),
                )
                return Ok(
                    SearchBooksOutput(
                        books=paged,
                        from_scraper=cached_data.get("from_scraper", False),
                    )
                )
            except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
                logger.warning(
                    "[SearchBooks] cache deserialisation error for query=%r: %s",
                    query,
                    exc,
                )

        # ── Step 2: Candidate retrieval ──────────────────────────────────────
        # F2 (Elasticsearch at scale): when a SearchPort is injected, unfiltered
        # free-text queries are routed through it to retrieve candidate ids at
        # scale, then hydrated from the authoritative BookRepo.  Fall back to
        # the local repo (Postgres FTS) when the engine raises, returns no
        # hits, or the query carries category/language/year filters the port
        # does not support.  Either way the ranked list is cached and sliced
        # identically below.
        searched_via_es: list[Book] | None = None
        has_filters = any(
            (
                input_dto.category_id is not None,
                input_dto.language is not None,
                input_dto.year_from is not None,
                input_dto.year_to is not None,
            )
        )
        if self._search_port is not None and not has_filters:
            searched_via_es = await self._candidates_from_search_port(input_dto, query)

        ranked: list[Book]
        if searched_via_es is not None:
            ranked = _rank(query, searched_via_es)
        else:
            # ── Step 2b: Local repo (Postgres FTS) ──────────────────────────
            # P2-2 fix: fetch a candidate *window* (page 1, up to _MAX_CANDIDATES)
            # instead of slicing to the requested page inside the repository.  The
            # repository previously applied LIMIT/OFFSET with
            # page_size=max_results, so `_rank` only ever sorted the single
            # SQL-selected page.  Now we rank the whole candidate window and apply
            # pagination *after* ranking (rank-then-slice).
            local_result = await self._repo.search(
                SearchQueryDTO.simple(
                    query=query,
                    page=1,
                    page_size=max(_MAX_CANDIDATES, input_dto.max_results),
                    filter_category_id=input_dto.category_id,
                    filter_language=input_dto.language,
                    filter_year_from=input_dto.year_from,
                    filter_year_to=input_dto.year_to,
                    sort=input_dto.sort,
                )
            )

            # C-4 fix: isinstance pattern-match — resolves mypy error at line 184.
            if isinstance(local_result, Err):
                # F841 fix: search_error is now captured via .unwrap_err(), logged
                # with structured fields, AND returned in Err(search_error) so the
                # caller always receives a typed failure signal. Previously the
                # variable was assigned via .value (runtime crash) and discarded.
                search_error: AppError = local_result.unwrap_err()
                logger.error(
                    "[SearchBooks] local repo failed for query=%r user_id=%s error=%s",
                    query,
                    input_dto.user_id,
                    search_error,
                )
                return Err(search_error)

            # C-4 fix: .unwrap() only after confirming Ok — resolves mypy line 192.
            ranked = _rank(query, list(local_result.unwrap().items))

            logger.info(
                "[SearchBooks] local results=%d for query=%r (user_id=%s)",
                len(ranked),
                query,
                input_dto.user_id,
            )

        # ── Step 3: Page slice (rank-then-slice) ─────────────────────────────
        final = _page_slice(ranked, input_dto.page, input_dto.max_results)

        # Cache the full ranked candidate list (uncached) so subsequent pages of
        # the same (query, filters, sort) can be served from it.
        cache_payload = json.dumps(
            {
                "books": [_book_to_dict(b) for b in ranked],
                "from_scraper": False,
            }
        )
        await self._cache.set(cache_key, cache_payload, _SEARCH_CACHE_TTL)

        logger.info(
            "[SearchBooks] returning %d/%d candidates (page=%d) for query=%r",
            len(final),
            len(ranked),
            input_dto.page,
            query,
        )

        return Ok(SearchBooksOutput(books=final, from_scraper=False))
