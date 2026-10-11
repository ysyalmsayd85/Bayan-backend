"""Pure domain service: parse "Title - Author.ext" filenames.

domain/services/filename_parser.py
──────────────────────────────────
Extracts (title, author, extension) from common naming conventions
in the Zamzam library corpus.  Supports both Arabic and Latin metadata
separators with RTL-aware handling.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

# Supported separators: em-dash, en-dash, hyphen-minus, Arabic dash (tatweel)
_SEPARATORS: str = r"[–—ـ\-]"

# Pattern:  Title <sep> Author.ext   OR   Author <sep> Title.ext
_SPLIT_PATTERN: re.Pattern[str] = re.compile(
    rf"\s*{_SEPARATORS}\s*",
)

_AUTHOR_PREFIXES: frozenset[str] = frozenset(
    {
        "د.",
        "د",
        "Dr.",
        "dr",
        "Prof.",
        "prof",
    }
)

_TITLE_ARTICLES: frozenset[str] = frozenset(
    {
        "the",
        "a",
        "an",
    }
)

_ESTONIAN_UPPER: str = r"ŠŽÕÄÖÜ"

_ARABIC_NAME_PREFIX: re.Pattern[str] = re.compile(
    r"^(?:أبو|ابن|بني|بن|عبد|عبد\s+ال|آل|ال)\s",
    re.IGNORECASE,
)

_ARABIC_ARTICLE: re.Pattern[str] = re.compile(r"^ال", re.IGNORECASE)


def _has_author_prefix(text: str) -> bool:
    """Check for an explicit author title prefix (Dr., Prof., د., etc.)."""
    stripped = text.strip()
    if not stripped:
        return False
    return any(stripped.startswith(kw) for kw in _AUTHOR_PREFIXES)


def _starts_with_title_article(text: str) -> bool:
    """Check if *text* starts with an English or Arabic article."""
    first = text.strip().split(maxsplit=1)[0].lower() if text.strip() else ""
    if first in _TITLE_ARTICLES:
        return True
    return bool(_ARABIC_ARTICLE.match(first))


def _looks_like_author(text: str) -> bool:
    """Rough heuristic: does *text* look like a person's name?"""
    stripped = text.strip()
    if not stripped:
        return False
    if _ARABIC_NAME_PREFIX.match(stripped):
        return True
    return bool(stripped[0].isupper() or stripped[0] in _ESTONIAN_UPPER)


@dataclass(frozen=True, slots=True, kw_only=True)
class ParsedFilename:
    """Result of a filename parse.

    When the filename does not match the expected pattern, the entire
    filename (minus extension) is returned as *title* and *author* is
    an empty string.
    """

    title: str
    author: str
    extension: str


def parse_filename(filename: str) -> ParsedFilename:
    """Parse *filename* into title, author, and extension.

    Convention
    ----------
    ``Title - Author.ext`` or ``Author - Title.ext`` (heuristic-based
    direction detection).

    If no separator is found, returns the stem as title and empty author.
    """
    stem, ext = os.path.splitext(filename.strip())
    ext = ext.lstrip(".").lower()

    parts = _SPLIT_PATTERN.split(stem, maxsplit=1)
    if len(parts) < 2:
        return ParsedFilename(title=stem.strip(), author="", extension=ext)

    left, right = parts[0].strip(), parts[1].strip()

    # Decide direction:
    # 1. Left has explicit author prefix (Dr. / Prof. / د.) → Author - Title.
    if _has_author_prefix(left):
        title, author = right, left
    # 2. Right has explicit author prefix → Title - Author.
    elif _has_author_prefix(right) or _starts_with_title_article(left):
        title, author = left, right
    # 4. Right starts with a title article → Author - Title.
    elif _starts_with_title_article(right) or (_looks_like_author(left) and not _looks_like_author(right)):
        title, author = right, left
    # 6. Default: Title - Author.
    else:
        title, author = left, right

    return ParsedFilename(title=title, author=author, extension=ext)
