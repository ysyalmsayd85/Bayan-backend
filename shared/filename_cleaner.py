"""Aggressive Text Cleaner — Removes Classification-Hostile Noise.

PURPOSE
───────
The autonomous channel indexer feeds book filenames and metadata into a
keyword-based category classifier.  Raw filenames are notoriously noisy:

  • ``"[ZamzamLibrary] كتاب أحكام الصلاة - ابن باز - نسخة كاملة (الطبعة 3).pdf"``
  • ``"12345-arabic-book-pdf-free-download-2024.pdf"``
  • ``"@LibraryChannel كتاب رواية الحرب والسلام مترجم 2023.pdf"``
  • ``"📚 Mastering Python Programming v3.2 [EBOOK] (2024).pdf"``

Every one of those filenames *contains a real book title* — but it's buried
under a layer of:

  * Telegram channel tags (``@Channel``, ``t.me/...``).
  * URLs and protocol prefixes.
  * Bracketed metadata (``[Edition]``, ``(Year)``, ``{ID}``).
  * Numeric identifiers and years (``12345``, ``2024``).
  * Edition / volume markers (``الطبعة الثالثة``, ``vol 2``).
  * Download-page keywords (``تحميل``, ``free``, ``download``, ``online``).
  * Format / type tokens (``pdf``, ``كتاب``, ``ebook``).
  * Emoji and pictographs (``📚``, ``🆕``).
  * Separators (``_``, ``-``, ``.``, ``|``).

If we feed that raw soup to the classifier, the keyword regex rules in
:mod:`domain.services.auto_categorize` will mis-fire (e.g. "download
2024" is not a clue about category) or — worse — miss real signals
because they're surrounded by junk.

This module provides ``clean_book_text(raw)`` — a deterministic
left-to-right pipeline that strips everything irrelevant and returns
the underlying semantic content.

DESIGN PRINCIPLES
─────────────────
* **Pure & deterministic.**  No I/O, no global state.  Same input
  always produces the same output.
* **Idempotent.**  ``clean(clean(x)) == clean(x)`` for every ``x``.
* **Preserves Arabic and Latin script.**  Only character classes that
  carry no classification signal are removed.
* **Used for CLASSIFICATION only.**  The original title is *still*
  stored in the database for display; this aggressive cleaning is
  applied solely to the corpus fed into the keyword matcher.

CLEAN ARCHITECTURE COMPLIANCE
─────────────────────────────
Lives in ``shared/`` because text cleaning is a primitive used across
multiple use cases (channel listener, discovery, search query
canonicalisation).  No domain or application imports.
"""

from __future__ import annotations

import re
from typing import Final

__all__ = ["clean_book_text", "extract_book_signal"]


# ══════════════════════════════════════════════════════════════════════════════
# Pre-compiled patterns  (one-time compile at import → fast hot path)
# ══════════════════════════════════════════════════════════════════════════════

# Telegram tags, URLs, mentions
_TG_AND_URL_RE: Final[re.Pattern[str]] = re.compile(
    r"@[A-Za-z0-9_]{3,}"  # @channel / @user
    r"|t\.me/\S+"  # t.me/channel
    r"|https?://\S+"  # http(s) URLs
    r"|www\.\S+",  # www.example.com
    re.IGNORECASE,
)

# File extensions for ebooks and archives
_FILE_EXT_RE: Final[re.Pattern[str]] = re.compile(
    r"\.(pdf|epub|mobi|djvu|azw3?|fb2|doc|docx|zip|rar|7z|cbr|cbz)\b",
    re.IGNORECASE,
)

# 4-digit years 1900-2099
_YEAR_RE: Final[re.Pattern[str]] = re.compile(r"\b(19|20)\d{2}\b")

# Standalone numeric IDs of 3+ digits (book IDs, post numbers, etc.)
# We keep 1-2 digit numbers because they may be volume numbers we want
# to preserve in `_parse_filename`.
_LONG_NUMBER_RE: Final[re.Pattern[str]] = re.compile(r"\b\d{3,}\b")

# Bracketed content: [foo], (foo), {foo}, <foo>
_BRACKETS_RE: Final[re.Pattern[str]] = re.compile(
    r"\[[^\[\]]*\]"
    r"|\([^()]*\)"
    r"|\{[^{}]*\}"
    r"|<[^<>]*>",
)

# Emoji / pictograph ranges (covers most common book-channel decorations)
_EMOJI_RE: Final[re.Pattern[str]] = re.compile(
    r"[\U0001F300-\U0001F9FF"  # Misc symbols & pictographs
    r"\U0001FA00-\U0001FAFF"  # Symbols & pictographs extended-A
    r"\U00002600-\U000027BF"  # Misc symbols + Dingbats
    r"\U0001F000-\U0001F1FF"  # Mahjong / Enclosed alphanumerics
    r"\U00002B00-\U00002BFF]",  # Misc symbols and arrows
)

# Edition / volume markers in Arabic and English (drop the whole phrase
# including the qualifier word — typically 1-2 tokens after the keyword).
_EDITION_MARKERS_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(الطبعة|الإصدار|الفصل|نسخة|طبعة|إصدار)\s+\S+"
    r"|\b(v|vol|version|edition|chapter|ch|part)\.?\s*\d+(\.\d+)?",
    re.IGNORECASE,
)

# Separators commonly used as visual delimiters in filenames
_SEPARATOR_RE: Final[re.Pattern[str]] = re.compile(r"[_\-\.\|\\\/~]+")

# Noise keywords (whole-word, case-insensitive).  Includes Arabic AND
# English variants of "free", "download", "pdf", "edition", etc.
_NOISE_WORDS: Final[tuple[str, ...]] = (
    # ── Arabic noise ─────────────────────────────────────────────────────
    "كتاب",
    "كتب",
    "الكتاب",
    "الكتب",
    "رواية",
    "روايات",
    "الرواية",
    "الروايات",
    "ملف",
    "ملفات",
    "الملف",
    "نسخة",
    "النسخة",
    "نسخه",
    "النسخه",
    "طبعة",
    "الطبعة",
    "إصدار",
    "الإصدار",
    "تحميل",
    "للتحميل",
    "حصرياً",
    "حصريا",
    "حصري",
    "مجاني",
    "مجانا",
    "مجانية",
    "كامل",
    "كاملة",
    "كامله",
    "الكامل",
    "الكاملة",
    "جديد",
    "جديدة",
    "الجديد",
    "الجديدة",
    "مترجم",
    "مترجمة",
    "المترجم",
    "المترجمة",
    "أونلاين",
    "اونلاين",
    "اون",
    "لاين",
    "بدي",
    "أبغى",
    "ابغى",
    "مؤلف",  # noise when used as filler
    # ── English noise ────────────────────────────────────────────────────
    "book",
    "books",
    "ebook",
    "ebooks",
    "pdf",
    "epub",
    "mobi",
    "azw",
    "azw3",
    "djvu",
    "free",
    "freely",
    "download",
    "downloads",
    "downloaded",
    "online",
    "offline",
    "edition",
    "editions",
    "version",
    "versions",
    "complete",
    "completely",
    "full",
    "new",
    "newly",
    "latest",
    "translated",
    "translation",
    "copy",
    "copies",
    "exclusive",
    "exclusively",
)

# Build a single regex matching any noise word as a whole token.
# Sorted by length descending so longer matches win (greedy).
_NOISE_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(?:" + "|".join(re.escape(w) for w in sorted(_NOISE_WORDS, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)

# Final whitespace collapser
_WHITESPACE_RE: Final[re.Pattern[str]] = re.compile(r"\s+")


# ══════════════════════════════════════════════════════════════════════════════
# Public API
# ══════════════════════════════════════════════════════════════════════════════


def clean_book_text(text: str) -> str:
    r"""Aggressively strip classification-hostile noise from *text*.

    The full pipeline (each step is idempotent):

    1. Strip Telegram tags, URLs, mentions.
    2. Strip ebook / archive file extensions.
    3. Strip bracketed content (``[…]``, ``(…)``, ``{…}``, ``<…>``).
    4. Strip edition / volume markers (``الطبعة الثالثة``, ``vol 2``).
    5. Strip 4-digit years (1900-2099).
    6. Strip standalone numeric IDs of 3+ digits.
    7. Strip emoji and pictographs.
    8. Replace separators (``_  -  .  |  \\  /  ~``) with spaces.
    9. Strip noise keywords (whole-word match).
    10. Collapse repeated whitespace; trim ends.

    Parameters
    ----------
    ──────────
    text:
        Raw filename, title, or any free-form text.  ``None`` /
        empty-string yields ``""``.

    Returns
    -------
    ───────
    str
        Clean text suitable for keyword classification.  May be empty
        when the input was pure noise.

    Examples
    --------
    ────────
    >>> clean_book_text("[ZamzamLibrary] كتاب أحكام الصلاة - ابن باز - نسخة كاملة (الطبعة 3).pdf")
    'أحكام الصلاة ابن باز'

    >>> clean_book_text("12345-arabic-book-pdf-free-download-2024.pdf")
    'arabic'

    >>> clean_book_text("@LibraryChannel كتاب رواية الحرب والسلام مترجم 2023.pdf")
    'الحرب والسلام'

    >>> clean_book_text("📚 Mastering Python Programming v3.2 [EBOOK] (2024).pdf")
    'Mastering Python Programming'

    """
    if not text:
        return ""

    # Step 1: Telegram tags, URLs
    text = _TG_AND_URL_RE.sub(" ", text)

    # Step 2: File extensions
    text = _FILE_EXT_RE.sub(" ", text)

    # Step 3: Bracketed content (run twice to catch nested brackets
    # that became un-nested after the first pass).
    text = _BRACKETS_RE.sub(" ", text)
    text = _BRACKETS_RE.sub(" ", text)

    # Step 4: Edition / volume markers
    text = _EDITION_MARKERS_RE.sub(" ", text)

    # Step 5: Years
    text = _YEAR_RE.sub(" ", text)

    # Step 6: Long numeric IDs
    text = _LONG_NUMBER_RE.sub(" ", text)

    # Step 7: Emoji
    text = _EMOJI_RE.sub(" ", text)

    # Step 8: Separators → spaces
    text = _SEPARATOR_RE.sub(" ", text)

    # Step 9: Noise keywords  (run after separators are gone so word
    # boundaries are real spaces, not punctuation).
    text = _NOISE_RE.sub(" ", text)

    # Step 10: Whitespace collapse + trim
    text = _WHITESPACE_RE.sub(" ", text).strip()

    return text


def extract_book_signal(
    *,
    filename: str,
    title: str = "",
    description: str = "",
) -> str:
    """Build a single classification-ready corpus from three noisy sources.

    Convenience wrapper that:
      * Cleans each input independently via :func:`clean_book_text`.
      * Concatenates the cleaned parts in priority order
        (title > description > filename).
      * Returns at most 2000 characters to bound regex backtracking
        in the downstream classifier.

    The title comes first because it's the strongest signal — if the
    classifier finds a match in the cleaned title alone, the
    description and filename never need to be scanned.

    Parameters
    ----------
    ──────────
    filename:
        Original Telegram filename or any noisy string.
    title:
        Resolved book title from metadata adapter.
    description:
        Resolved description from metadata adapter.

    Returns
    -------
    ───────
    str
        Single classification corpus.  May be empty when every input
        was pure noise.

    Examples
    --------
    ────────
    >>> extract_book_signal(
    ...     filename="[Lib] أحكام الصيام - ابن باز.pdf",
    ...     title="أحكام الصيام والاعتكاف",
    ...     description="فقه إسلامي شامل لأحكام شهر رمضان",
    ... )
    'أحكام الصيام والاعتكاف فقه إسلامي شامل لأحكام شهر رمضان أحكام الصيام ابن باز'

    """
    clean_title = clean_book_text(title)
    clean_description = clean_book_text(description)
    clean_filename = clean_book_text(filename)

    parts = [p for p in (clean_title, clean_description, clean_filename) if p]
    if not parts:
        return ""

    combined = " ".join(parts)
    # Bound to a sane length to avoid pathological regex backtracking
    # in the downstream keyword classifier.
    return combined[:2000]
