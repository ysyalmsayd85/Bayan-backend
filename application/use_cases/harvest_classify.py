"""application/use_cases/harvest_classify.py.

Classification phase of the harvest pipeline.
Extracted from harvest_book_use_case.py in Stage 2.3 to reduce the
829-line god object.

Provides the 48-category reclassification as a standalone async function.
"""

from __future__ import annotations

import logging
from dataclasses import replace as _dc_replace

from application.ports.repositories.book_repo import BookRepo
from application.services.categorization_service import CategorizationService
from shared.ids import BookId
from shared.result import Err

logger = logging.getLogger(__name__)


async def classify_and_update_category(
    book_repo: BookRepo,
    categorizer: CategorizationService,
    book_id: BookId,
) -> None:
    """Reclassify a freshly-harvested book over the 48-category tree (Phase B).

    Reads the book (now carrying real title/author/description), runs the
    shared two-pass classifier, and patches ``category_id`` when it changes.
    Never raises and never fails the harvest — classification is a best-
    effort enrichment layered on top of a successful download.

    Parameters
    ----------
    book_repo:
        Book repository port.
    categorizer:
        Categorization service for 48-category classification.
    book_id:
        The book ID to reclassify.

    """
    book_res = await book_repo.get_by_id(book_id)
    if isinstance(book_res, Err):
        logger.warning(
            "[Harvest._classify] could not load book_id=%s for classification: %s",
            book_id,
            book_res.unwrap_err(),
        )
        return
    book = book_res.unwrap()

    corpus = " ".join(part for part in (book.title, book.author, book.description) if part)
    outcome = await categorizer.classify(
        corpus=corpus,
        fallback_category_id=book.category_id or 0,
    )

    if outcome.category_id == book.category_id:
        logger.info(
            "[Harvest._classify] book_id=%s already in category=%s (via=%s) — no change",
            book_id,
            outcome.category_id,
            outcome.matched_via,
        )
        return

    updated = _dc_replace(book, category_id=outcome.category_id)
    upd_res = await book_repo.update(updated)
    if isinstance(upd_res, Err):
        logger.warning(
            "[Harvest._classify] failed to patch category for book_id=%s (%s → %s): %s",
            book_id,
            book.category_id,
            outcome.category_id,
            upd_res.unwrap_err(),
        )
        return

    logger.info(
        "[Harvest._classify] ✓ book_id=%s reclassified %s → %s (via=%s confident=%s subcat=%s)",
        book_id,
        book.category_id,
        outcome.category_id,
        outcome.matched_via,
        outcome.confident,
        outcome.is_subcategory,
    )
