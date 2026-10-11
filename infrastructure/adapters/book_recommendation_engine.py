"""Hybrid recommendation engine — content + popularity (F5).

infrastructure/adapters/book_recommendation_engine.py
───────────────────────────────────────────────────────

A pragmatic, dependency-light recommendation backend that satisfies the
``RecommendationPort`` contract without external ML infrastructure.

Signals used
────────────
* **Reading history**  — saved books + reading progress rows are the
  strongest explicit affinity signal.  Their categories form the user's
  preference profile and the pool of already-interacted books is excluded.
* **Category affinity** — weighted by how many interacted books fall into
  each category; books inside the top-3 categories are added as candidates.
* **Global popularity** — trending books contribute a small boost and seed
  the pool for cold-start (new) users.

Every repo call degrades gracefully: a failing signal silently drops out so
the endpoint still returns PopularityFallback candidates.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime

from application.ports.external.recommendation_port import RecommendationPort
from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.library_repo import LibraryRepo
from application.ports.repositories.reader_repo import ReaderRepo
from domain.entities.book import Book
from shared.errors import AppError
from shared.ids import BookId, UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)

_EPOCH = datetime(2000, 1, 1, tzinfo=UTC)
_MAX_SIGNAL_BOOKS = 60
_TRENDING_POOL = 40
_AFFINITY_CATEGORIES = 3
# Bounded category scan for the candidate pool (deep-audit §10.2): a category
# with tens of thousands of books must not be fully materialised per request.
_CATEGORY_POOL = 100

_TRENDING_BOOST = 1.0
_NEW_ARRIVAL_BOOST = 0.5
_CATEGORY_AFFINITY_WEIGHT = 10.0


class BookRecommendationEngine(RecommendationPort):
    """Content-aware + popularity hybrid recommendation engine."""

    def __init__(
        self,
        *,
        book_repo: BookRepo,
        library_repo: LibraryRepo,
        reader_repo: ReaderRepo,
    ) -> None:
        self._book_repo = book_repo
        self._library_repo = library_repo
        self._reader_repo = reader_repo

    async def get_recommendations(
        self,
        user_id: UserId | None,
        limit: int = 20,
    ) -> Result[list[Book], AppError]:
        """Return up to *limit* personalised recommendations for *user_id*.

        Anonymous callers (``user_id=None``) receive a popularity fallback.
        """
        try:
            if user_id is None:
                candidates, boosts = await self._candidate_pool(Counter(), limit)
                ranked = self._rank(candidates, boosts, Counter(), seen=set())
            else:
                affinity, seen = await self._collect_signals(user_id)
                candidates, boosts = await self._candidate_pool(affinity, limit)
                ranked = self._rank(candidates, boosts, affinity, seen)
            return Ok(ranked[:limit])
        except Exception as exc:  # pragma: no cover - defensive boundary
            logger.error("[RecommendationEngine] unexpected failure: %s", exc, exc_info=True)
            return Err(AppError.INTERNAL)

    # ── signal collection ──────────────────────────────────────────────────

    async def _collect_signals(
        self,
        user_id: UserId,
    ) -> tuple[Counter[int], set[int]]:
        """Return ``(category_affinity, seen_book_ids)`` for *user_id*."""
        affinity: Counter[int] = Counter()
        seen: set[int] = set()

        saved_result = await self._library_repo.get_saved_books(user_id)
        if saved_result.is_err():
            logger.warning("[RecommendationEngine] saved_books failed: %s", saved_result.unwrap_err())
        else:
            seen.update(s.book_id for s in saved_result.unwrap())

        progress_result = await self._reader_repo.list_reading_progress_since(user_id, since=_EPOCH)
        if progress_result.is_err():
            logger.warning("[RecommendationEngine] reading_progress failed: %s", progress_result.unwrap_err())
        else:
            seen.update(p.book_id for p in progress_result.unwrap())

        if seen:
            sample_ids = [BookId(bid) for bid in list(seen)[:_MAX_SIGNAL_BOOKS]]
            books_result = await self._book_repo.get_by_ids(sample_ids)
            if books_result.is_ok():
                for book in books_result.unwrap().values():
                    if book.category_id is not None:
                        affinity[book.category_id] += 1

        return affinity, seen

    # ── candidate pool ────────────────────────────────────────────────────

    async def _candidate_pool(
        self,
        affinity: Counter[int],
        limit: int,
    ) -> tuple[list[Book], dict[int, float]]:
        """Build a de-duplicated candidate pool and per-book popularity boosts."""
        pool: dict[int, Book] = {}
        boosts: dict[int, float] = {}

        def _absorb(books: Sequence[Book], boost: float) -> None:
            for book in books:
                if book.id not in pool:
                    pool[book.id] = book
                    boosts[book.id] = 0.0
                boosts[book.id] = max(boosts[book.id], boost)

        trending_result = await self._book_repo.get_trending_books(limit=max(limit, _TRENDING_POOL))
        if trending_result.is_err():
            logger.warning("[RecommendationEngine] trending failed: %s", trending_result.unwrap_err())
        else:
            _absorb(trending_result.unwrap(), _TRENDING_BOOST)

        for category_id, _ in affinity.most_common(_AFFINITY_CATEGORIES):
            cat_result = await self._book_repo.get_books_by_category(category_id, limit=_CATEGORY_POOL)
            if cat_result.is_err():
                logger.warning(
                    "[RecommendationEngine] books_by_category(%s) failed: %s",
                    category_id,
                    cat_result.unwrap_err(),
                )
            else:
                _absorb(cat_result.unwrap(), 0.0)

        if len(pool) < limit:
            arrivals_result = await self._book_repo.get_new_arrivals(limit=limit * 2)
            if arrivals_result.is_err():
                logger.warning("[RecommendationEngine] new_arrivals failed: %s", arrivals_result.unwrap_err())
            else:
                _absorb(arrivals_result.unwrap(), _NEW_ARRIVAL_BOOST)

        return list(pool.values()), boosts

    # ── ranking ───────────────────────────────────────────────────────────

    def _rank(
        self,
        candidates: list[Book],
        boosts: dict[int, float],
        affinity: Counter[int],
        seen: set[int],
    ) -> list[Book]:
        """Score candidates, dropping books the user already interacted with."""
        scored: list[tuple[float, Book]] = []
        for book in candidates:
            if book.id in seen:
                continue
            score = boosts.get(book.id, 0.0)
            if book.category_id is not None:
                score += affinity.get(book.category_id, 0) * _CATEGORY_AFFINITY_WEIGHT
            scored.append((score, book))

        scored.sort(key=lambda item: (-item[0], item[1].title))
        return [book for _, book in scored]
