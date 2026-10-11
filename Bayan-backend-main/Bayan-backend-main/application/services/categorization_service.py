"""Shared two-pass 48-category classifier.

application/services/categorization_service.py
──────────────────────────────────────────────────────────────────────────────

WHY THIS EXISTS (Phase B)
─────────────────────────
The two-pass classification ladder used to live *inside*
``IndexChannelDocumentUseCase`` (``_classify_two_pass`` + ``_load_categories``),
so only the channel-listener path classified books across the full 48-category
tree.  The harvester and daily-discovery paths did not classify at all — they
inherited whatever coarse ``category_id`` the phantom book carried.

This service extracts that ladder verbatim so EVERY intake path
(channel listener, harvester, discovery) classifies identically:

  * Pass 0 — empty corpus            → fallback.
  * Pass 1 — keyword classifier      → root-category hint (10 roots).
  * Pass 2 — DB matcher (children)   → refine to a subcategory under the hint.
  * Pass 3 — DB matcher (full tree)  → last-chance match when Pass 1 is unsure.
  * Pass 4 — fallback                → keyword default, else the caller's fallback.

The actual matching is delegated to the existing PURE domain services
(``auto_categorize`` + ``category_matcher``); this class only orchestrates them
and loads the category tree from the ``CategoryRepo`` port.

CLEAN ARCHITECTURE
──────────────────
Application-layer service: it depends on a repository PORT (``CategoryRepo``)
and on pure domain services — never on infrastructure. ``category_repo`` is
OPTIONAL; when absent the service degrades to single-pass keyword
classification (still 10-root correct) and never raises.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.repositories.category_repo import CategoryRepo
from domain.entities.category import Category
from domain.services.auto_categorize import CategoryResult, guess_category_result
from domain.services.category_matcher import (
    CategoryMatchResult,
    find_best_category,
    find_best_subcategory,
)

logger = logging.getLogger(__name__)

__all__ = ["CategorizationService", "ClassificationOutcome"]


@dataclass(frozen=True, slots=True, kw_only=True)
class ClassificationOutcome:
    """Result of a two-pass classification.

    ``category_id`` is ALWAYS a usable value — the fallback guarantees it even
    when every classifier fails.

    matched_via — "subcategory" | "main" | "full_tree" | "fallback".
    """

    category_id: int
    confident: bool
    matched_via: str
    matched_pattern: str | None
    is_subcategory: bool


class CategorizationService:
    """Two-pass 48-category classifier, reusable across every intake path."""

    def __init__(self, category_repo: CategoryRepo | None = None) -> None:
        """Inject an optional CategoryRepo for DB-backed classification."""
        self._category_repo = category_repo

    async def classify(
        self,
        *,
        corpus: str,
        fallback_category_id: int,
        hint: str | None = None,
    ) -> ClassificationOutcome:
        """Run the two-pass categorisation ladder over *corpus*.

        Parameters
        ----------
        ──────────
        corpus:
            Searchable text for the book (title + author + description, etc.).
        fallback_category_id:
            Category returned when every classifier is inconclusive — pass the
            book's CURRENT ``category_id`` so a failed run never downgrades it.
        hint:
            Optional high-priority category hint (e.g. folder name from an
            archive).  If the hint matches a root category it is used directly
            with ``matched_via="hint"``; otherwise it is folded into the corpus
            for downstream matching.

        """
        # ── Pass 0: hint-based override ──
        if hint and hint.strip():
            hint_result: CategoryResult = guess_category_result(hint)
            if hint_result.confident and hint_result.category_id is not None:
                logger.info(
                    "[Categorize] hint %r → category_id=%d (confident)",
                    hint,
                    hint_result.category_id,
                )
                return ClassificationOutcome(
                    category_id=hint_result.category_id,
                    confident=True,
                    matched_via="hint",
                    matched_pattern=hint_result.matched_pattern,
                    is_subcategory=False,
                )
            # Fold hint into the corpus for downstream matching.
            corpus = f"{hint} {corpus}".strip()

        if not corpus.strip():
            logger.warning("[Categorize] empty corpus — using fallback=%d", fallback_category_id)
            return ClassificationOutcome(
                category_id=fallback_category_id,
                confident=False,
                matched_via="fallback",
                matched_pattern=None,
                is_subcategory=False,
            )

        # ── Pass 1: keyword classifier (always runs — fast & deterministic) ──
        kw_result: CategoryResult = guess_category_result(corpus)

        # Load the full category tree once (CategoryRepo caches internally).
        categories = await self._load_categories()

        # ── Pass 2: subcategory refinement under a confident main category ──
        if kw_result.confident and kw_result.category_id is not None and categories:
            sub_match: CategoryMatchResult = find_best_subcategory(corpus, categories, parent_id=kw_result.category_id)
            if sub_match.category_id is not None:
                return ClassificationOutcome(
                    category_id=sub_match.category_id,
                    confident=sub_match.confident or kw_result.confident,
                    matched_via="subcategory",
                    matched_pattern=", ".join(sub_match.matched_tokens) or None,
                    is_subcategory=sub_match.is_subcategory,
                )
            # No subcategory matched — keep the main category from Pass 1.
            return ClassificationOutcome(
                category_id=kw_result.category_id,
                confident=True,
                matched_via="main",
                matched_pattern=kw_result.matched_pattern,
                is_subcategory=False,
            )

        # ── Pass 3: full-tree DB search (Pass 1 wasn't confident) ──
        if categories:
            full_match: CategoryMatchResult = find_best_category(corpus, categories)
            if full_match.category_id is not None:
                return ClassificationOutcome(
                    category_id=full_match.category_id,
                    confident=full_match.confident,
                    matched_via="full_tree",
                    matched_pattern=", ".join(full_match.matched_tokens) or None,
                    is_subcategory=full_match.is_subcategory,
                )

        # ── Pass 4: fallback ──
        # Honour the keyword default bucket if present (it's the curated
        # default of the keyword rules), else the caller-supplied fallback.
        if kw_result.category_id is not None:
            return ClassificationOutcome(
                category_id=kw_result.category_id,
                confident=False,
                matched_via="main",
                matched_pattern=kw_result.matched_pattern,
                is_subcategory=False,
            )

        return ClassificationOutcome(
            category_id=fallback_category_id,
            confident=False,
            matched_via="fallback",
            matched_pattern=None,
            is_subcategory=False,
        )

    async def _load_categories(self) -> list[Category]:
        """Load the full category tree, or ``[]`` on repo failure / no repo.

        Never raises: when the repo is missing or errors, the service degrades
        to single-pass keyword classification.
        """
        if self._category_repo is None:
            return []
        result = await self._category_repo.get_all()
        if result.is_err():
            logger.warning(
                "[Categorize] CategoryRepo.get_all Err(%s) — subcategory refinement disabled for this run",
                result.unwrap_err().name,
            )
            return []
        return list(result.unwrap())
