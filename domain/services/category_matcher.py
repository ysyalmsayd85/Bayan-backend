"""Dynamic Category Matcher — DB-Driven 48-Category Tree Support.

domain/services/category_matcher.py
──────────────────────────────────────────────────────────────────────────────

PURPOSE
───────
The hardcoded :mod:`domain.services.auto_categorize` classifier handles
only the **10 root categories** (id 1-10).  Real catalogues — including
this library — extend that with dozens of subcategories (e.g. parent
"Computing & Technology" / id 8 might have children "Programming",
"Cybersecurity", "Networks", "AI", "Databases", …).

This module provides a DB-driven matcher that:

  1. Accepts the full :class:`Category` list (loaded via
     :class:`CategoryRepo`).
  2. Compares input text against each category's *name* via token
     overlap with Arabic-aware normalisation.
  3. Prefers the most specific subcategory whose tokens appear in the
     text — falling back to the parent when no child matches.

TWO-PASS STRATEGY
─────────────────
Combined with :func:`auto_categorize.guess_category_result`, callers
get a powerful two-pass classifier:

  Pass 1 (KEYWORD, hardcoded)
      ``guess_category_result(text)`` → main category id (1-10) + confidence.
      Fast, deterministic, hand-tuned.

  Pass 2 (CONTENT, DB-driven)
      ``find_best_subcategory(text, categories, parent_id=<pass-1-id>)``
      Searches children of the matched parent to refine to a
      subcategory.  Returns the parent's id when no child wins.

  Fallback
      ``find_best_category(text, categories)`` — full-tree search when
      Pass 1 is uncertain or rejected.

ALGORITHM — TOKEN OVERLAP
─────────────────────────
For each category name (e.g. "أمن المعلومات والشبكات"):

  1. Apply :func:`shared.text_normalize.fold_arabic` (strip diacritics,
     normalise alef variants, ta marbuta, etc.).
  2. Lowercase and tokenize on non-word boundaries.
  3. Drop tokens shorter than 3 chars and Arabic/English stop words.
  4. Build a frozenset of remaining tokens.

The score for a (text, category) pair is the size of their token
intersection.  A category is considered a "match" only when the
intersection is non-empty AND the score meets the configured
``min_score``.  Ties are broken by:

  1. Depth: subcategories outrank their parents.
  2. Score: more overlap wins.
  3. ID: lower id wins (deterministic for testing).

CLEAN ARCHITECTURE COMPLIANCE
─────────────────────────────
Lives in ``domain/services/`` because:
  * It operates on :class:`Category` domain entities.
  * It has zero infrastructure dependencies.
  * Its output is consumed by the application layer.

All inputs flow in via parameters — no global state, no repos.  The
caller is responsible for loading the categories from a port and
passing the list in.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from domain.entities.category import Category
from shared.text_normalize import fold_arabic

logger = logging.getLogger(__name__)

__all__ = [
    "CategoryMatchResult",
    "find_best_category",
    "find_best_subcategory",
    "tokenize_for_matching",
]


# ══════════════════════════════════════════════════════════════════════════════
# Tunables
# ══════════════════════════════════════════════════════════════════════════════

# Minimum token length to keep — short tokens (و, في, the, of) produce noise.
_MIN_TOKEN_LEN: Final[int] = 3

# Minimum score required for a match to be returned.  ``1.0`` means
# "at least one token must overlap".  Increase to require multi-token
# matches for high-precision classification at the cost of recall.
_DEFAULT_MIN_SCORE: Final[float] = 1.0

# Confidence threshold — a result with score >= this is marked
# ``confident=True``.  Two-token overlaps are typically meaningful;
# single-token overlaps can be coincidental.
_CONFIDENT_THRESHOLD: Final[float] = 2.0

# Bonus added to subcategory scores so children outrank parents on ties.
_SUBCATEGORY_BONUS: Final[float] = 0.5

# Arabic + English connectives and articles that carry no classification
# value.  Folded form is what we compare against (post ``fold_arabic``).
_STOP_WORDS: Final[frozenset[str]] = frozenset(
    {
        # Arabic
        "ال",
        "و",
        "في",
        "من",
        "إلى",
        "الى",
        "على",
        "عن",
        "هذا",
        "هذه",
        "ذلك",
        "تلك",
        "كل",
        "بعض",
        "غير",
        "بين",
        "عند",
        "مع",
        "أو",
        "او",
        # English
        "and",
        "the",
        "of",
        "in",
        "on",
        "for",
        "to",
        "by",
        "with",
        "from",
        "at",
        "as",
        "or",
        "an",
        "is",
        "a",
        "be",
        "this",
        "that",
    }
)

# Token extraction regex — Unicode word chars
_TOKEN_RE: Final[re.Pattern[str]] = re.compile(r"\w+", re.UNICODE)


# ══════════════════════════════════════════════════════════════════════════════
# Public DTO
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True)
class CategoryMatchResult:
    """Outcome of a category match search.

    Fields
    ──────
    category_id:
        The id of the best-matching category, or ``None`` when nothing
        passed the threshold.
    confident:
        ``True`` when ``score >= _CONFIDENT_THRESHOLD`` (≥ 2 overlapping
        tokens by default).  Use as a signal to skip LLM second-pass.
    score:
        Raw score (token overlap count + subcategory bonus).
    matched_tokens:
        The tokens that fired the match — useful for audit logging.
    parent_id:
        ``parent_id`` of the matched category, or ``None`` for roots.
    is_subcategory:
        Convenience flag: ``True`` when ``parent_id is not None``.
    """

    category_id: int | None
    confident: bool
    score: float
    matched_tokens: tuple[str, ...]
    parent_id: int | None
    is_subcategory: bool


_EMPTY_RESULT: Final[CategoryMatchResult] = CategoryMatchResult(
    category_id=None,
    confident=False,
    score=0.0,
    matched_tokens=(),
    parent_id=None,
    is_subcategory=False,
)


# ══════════════════════════════════════════════════════════════════════════════
# Pure helpers
# ══════════════════════════════════════════════════════════════════════════════


def tokenize_for_matching(text: str) -> frozenset[str]:
    """Extract searchable tokens from *text*.

    Pipeline
    ────────
    1. Lowercase.
    2. :func:`shared.text_normalize.fold_arabic` — diacritic removal,
       alef-form normalisation, ta-marbuta normalisation.
    3. Extract Unicode word characters via regex.
    4. Drop tokens shorter than :data:`_MIN_TOKEN_LEN`.
    5. Drop tokens in :data:`_STOP_WORDS`.

    Returns
    -------
    ───────
    frozenset[str]
        Empty when input was empty or pure noise.

    Examples
    --------
    ────────
    >>> tokenize_for_matching("أحكام الصيام في الفقه الإسلامي")
    frozenset({'الفقه', 'الاسلامي', 'الصيام', 'احكام'})

    >>> tokenize_for_matching("Mastering Python Programming")
    frozenset({'mastering', 'python', 'programming'})

    >>> tokenize_for_matching("في و من")  # only stop words
    frozenset()

    """
    if not text:
        return frozenset()

    folded = fold_arabic(text.lower())
    raw_tokens = _TOKEN_RE.findall(folded)
    return frozenset(t for t in raw_tokens if len(t) >= _MIN_TOKEN_LEN and t not in _STOP_WORDS)


# ══════════════════════════════════════════════════════════════════════════════
# Internal: scored search
# ══════════════════════════════════════════════════════════════════════════════


def _score_one(
    text_tokens: frozenset[str],
    category: Category,
) -> tuple[float, tuple[str, ...]]:
    """Compute ``(score, matched_tokens)`` for one (text, category) pair.

    Returns ``(0.0, ())`` when no tokens overlap — caller treats this
    as "no match".
    """
    cat_tokens = tokenize_for_matching(category.name)
    if not cat_tokens:
        return 0.0, ()

    common = text_tokens & cat_tokens
    if not common:
        return 0.0, ()

    score = float(len(common))
    # Subcategory bonus — encourages selecting the most specific match.
    if not category.is_root:
        score += _SUBCATEGORY_BONUS

    return score, tuple(sorted(common))


def _search(
    text_tokens: frozenset[str],
    categories: Iterable[Category],
    *,
    restrict_to_parent: int | None,
    min_score: float,
) -> CategoryMatchResult:
    """Search over a category iterable with optional parent restriction.

    Returns the highest-scoring match meeting *min_score*, or
    :data:`_EMPTY_RESULT` when nothing qualifies.
    """
    if not text_tokens:
        return _EMPTY_RESULT

    best_score: float = 0.0
    best_cat: Category | None = None
    best_tokens: tuple[str, ...] = ()

    for cat in categories:
        # Apply parent restriction if configured
        if restrict_to_parent is not None:
            if cat.parent_id != restrict_to_parent:
                continue
            # Edge case: the parent itself might appear in the iterable —
            # explicitly skip it to keep semantics ("find a CHILD of X").
            if cat.id == restrict_to_parent:
                continue

        score, matched = _score_one(text_tokens, cat)
        if score < min_score:
            continue

        # Tie-breakers (in order of precedence):
        # 1. Higher score wins.
        # 2. On equal score, lower id wins (deterministic).
        if score > best_score or (score == best_score and best_cat is not None and cat.id < best_cat.id):
            best_score = score
            best_cat = cat
            best_tokens = matched

    if best_cat is None:
        return _EMPTY_RESULT

    return CategoryMatchResult(
        category_id=best_cat.id,
        confident=best_score >= _CONFIDENT_THRESHOLD,
        score=best_score,
        matched_tokens=best_tokens,
        parent_id=best_cat.parent_id,
        is_subcategory=not best_cat.is_root,
    )


# ══════════════════════════════════════════════════════════════════════════════
# Public API
# ══════════════════════════════════════════════════════════════════════════════


def find_best_category(
    text: str,
    categories: Iterable[Category],
    *,
    min_score: float = _DEFAULT_MIN_SCORE,
) -> CategoryMatchResult:
    """Search the FULL category tree for the best match against *text*.

    Use this when you have no hint about which root category the book
    belongs to — e.g. when :func:`auto_categorize.guess_category_result`
    returned a non-confident result.

    Parameters
    ----------
    ──────────
    text:
        Pre-cleaned text (typically the output of
        :func:`shared.filename_cleaner.extract_book_signal`).
    categories:
        Iterable of all categories in the tree.
    min_score:
        Minimum overlap to consider a match.  Default ``1.0`` (at least
        one token must match).

    Returns
    -------
    ───────
    :class:`CategoryMatchResult`
        ``category_id is None`` when nothing scored above *min_score*.

    """
    text_tokens = tokenize_for_matching(text)
    result = _search(
        text_tokens,
        categories,
        restrict_to_parent=None,
        min_score=min_score,
    )
    if result.category_id is not None:
        logger.debug(
            "[CategoryMatcher] full-tree match: cat_id=%d score=%.1f tokens=%s",
            result.category_id,
            result.score,
            result.matched_tokens,
        )
    return result


def find_best_subcategory(
    text: str,
    categories: Iterable[Category],
    *,
    parent_id: int,
    min_score: float = _DEFAULT_MIN_SCORE,
) -> CategoryMatchResult:
    """Search the CHILDREN of *parent_id* for the best match against *text*.

    Use this as the second pass after
    :func:`auto_categorize.guess_category_result` identified the main
    category — it refines the result to a specific subcategory.

    Parameters
    ----------
    ──────────
    text:
        Pre-cleaned text.
    categories:
        Full category list (the function filters internally).
    parent_id:
        The root category id whose children to scan.
    min_score:
        Minimum overlap.  Default ``1.0``.

    Returns
    -------
    ───────
    :class:`CategoryMatchResult`
        ``category_id is None`` when no child matched.  The caller is
        expected to fall back to *parent_id* in that case.

    """
    text_tokens = tokenize_for_matching(text)
    result = _search(
        text_tokens,
        categories,
        restrict_to_parent=parent_id,
        min_score=min_score,
    )
    if result.category_id is not None:
        logger.debug(
            "[CategoryMatcher] subcategory match under parent=%d: cat_id=%d score=%.1f tokens=%s",
            parent_id,
            result.category_id,
            result.score,
            result.matched_tokens,
        )
    return result
