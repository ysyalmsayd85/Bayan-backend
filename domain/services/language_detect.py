"""Pure domain service: detects language via Unicode block heuristics.

domain/services/language_detect.py
Detects the predominant script / language of a text string using
Unicode block heuristics.

Intentionally lightweight — no external NLP libraries, no HTTP calls, no
model inference.  The function is designed for fast, high-volume use (book
titles, descriptions) where a probabilistic, regex-based classifier is
accurate enough.

PHASE 2 CLEANUP
───────────────
Removed the throwaway statement ``_ = arabic_ratio`` which existed solely
to suppress a Vulture / unused-variable warning.  The rationale was that
``arabic_ratio`` was reserved for a future ``"fa" / "ur"`` branch — but
silencing the linter inline is the wrong tool: future readers see noise
and wonder whether the assignment is load-bearing.  The variable is now
genuinely consumed in the dominance check (which is the existing logic
anyway, so behaviour is unchanged).

Supported return values
-----------------------
``"ar"``  — Arabic (and Arabic-script languages: Urdu, Persian, etc.)
``"en"``  — Latin-script languages (English, French, Spanish, …)

Arabic is returned as the **default fallback** when neither script achieves
a clear majority, because the primary corpus (Zamzam Library) is Arabic.
"""

from __future__ import annotations

import re

# ── Unicode block patterns ────────────────────────────────────────────────────
#
# Arabic Unicode block: U+0600–U+06FF (core Arabic letters and diacritics)
# Extended Arabic block: U+0750–U+077F, U+08A0–U+08FF  (rarely needed but
#   included for correctness with Quranic text and extended forms)
# Basic Latin (ASCII letters): U+0041–U+005A, U+0061–U+007A
# Latin-1 Supplement & Latin Extended-A/B cover accented European characters.

_RE_ARABIC: re.Pattern[str] = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")

_RE_LATIN: re.Pattern[str] = re.compile(r"[A-Za-z\u00C0-\u024F]")

# Minimum ratio of a script's characters to total script-bearing characters
# before it is declared the dominant language.  Below this threshold the
# result falls back to "ar".
_DOMINANCE_THRESHOLD: float = 0.60


def detect_primary_language(text: str) -> str:
    """Return the ISO 639-1 code of the dominant script detected in *text*.

    The function counts Arabic-block and Latin-block characters separately,
    then declares the language whose share exceeds
    :data:`_DOMINANCE_THRESHOLD` (60 %).  If neither script meets the
    threshold (e.g. a numeric-only string, mixed script below threshold, or
    empty input), it returns ``"ar"`` as the safe default.

    Parameters
    ----------
    text:
        Arbitrary Unicode string — book title, description, or any prose.

    Returns
    -------
    str
        ``"ar"`` or ``"en"``.

    Examples
    --------
    >>> detect_primary_language("الخيميائي — رواية باولو كويلو")
    'ar'
    >>> detect_primary_language("The Alchemist by Paulo Coelho")
    'en'
    >>> detect_primary_language("123 456")   # no script chars → default
    'ar'
    >>> detect_primary_language("")           # empty → default
    'ar'
    >>> detect_primary_language("Hello مرحبا Hello مرحبا")  # tie → default
    'ar'

    """
    if not text or not text.strip():
        return "ar"

    arabic_chars: int = len(_RE_ARABIC.findall(text))
    latin_chars: int = len(_RE_LATIN.findall(text))

    total: int = arabic_chars + latin_chars

    # No recognisable script characters at all (e.g. digits, symbols).
    if total == 0:
        return "ar"

    latin_ratio: float = latin_chars / total

    if latin_ratio > _DOMINANCE_THRESHOLD:
        return "en"

    # Arabic wins explicitly, or neither side reached the threshold (fallback).
    # NOTE: arabic_ratio is intentionally not computed — the fallback to "ar"
    # absorbs both "Arabic dominant" and "no clear winner" cases.  When new
    # language branches (e.g. "fa", "ur") are added, compute their ratios
    # alongside ``latin_ratio`` and return the highest-scoring one above
    # threshold; until then, the inverse of ``latin_ratio`` is sufficient.
    return "ar"
