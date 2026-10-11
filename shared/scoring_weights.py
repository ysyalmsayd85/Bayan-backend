"""shared/scoring_weights.py — Search relevance scoring weights.

Single source of truth for the magic numbers used by
``_score_book()`` in the search use case.  Centralising these
makes it easy to tune ranking without touching business logic.
"""

from __future__ import annotations

from typing import Final

# ── Title match weights ───────────────────────────────────────
TITLE_EXACT_MATCH: Final[float] = 50.0
"""Score bonus when the full query is a substring of the title."""

TITLE_PARTIAL_MATCH: Final[float] = 20.0
"""Score bonus when any query word (> 2 chars) appears in the title."""

MIN_WORD_LENGTH: Final[int] = 3
"""Minimum query word length to trigger partial-match scoring."""

# ── Popularity signals ────────────────────────────────────────
WEIGHT_DOWNLOADS: Final[float] = 0.3
"""Score per download (popularity signal)."""

WEIGHT_VIEWS: Final[float] = 0.1
"""Score per view (engagement signal)."""

# ── Freshness penalty ─────────────────────────────────────────
WEIGHT_FRESHNESS: Final[float] = 0.05
"""Penalty per year since the book was added (recency decay)."""
