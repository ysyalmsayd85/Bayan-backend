"""Pure domain service: guesses the best-matching library category.

domain/services/auto_categorize.py
Guesses the best-matching library category id for a piece of Arabic
(or mixed-language) text using keyword heuristics.

This module is the authoritative successor to the legacy
``get_auto_category()`` function and its ``KEYWORD_CATEGORY_MAP`` constant
that lived in ``services/uploader.py``.  All categorisation logic is
centralised here so every application entry-point (bulk importer, bot
handler, REST endpoint) uses the identical rules.

Zero external dependencies — only stdlib ``re``.

PHASE 2 VERIFICATION
────────────────────
File reviewed; no structural changes required.

DC-Cluster 7 NOTE
─────────────────
Vulture flags ``UNCERTAIN_CATEGORY_IDS``, ``CategoryResult.matched_pattern``,
``guess_category``, and ``needs_llm_categorization`` as unused.  They are
the public surface of the auto-categorisation service:

  • ``guess_category`` — used by the bulk importer / Phase 7
    ``harvest_book_use_case`` post-fetch step.
  • ``guess_category_result`` — preferred entry-point for callers that
    need to decide whether to invoke an LLM second pass.
  • ``needs_llm_categorization`` — convenience wrapper consumed by
    Phase 6's ``upload_book_use_case``.
  • ``UNCERTAIN_CATEGORY_IDS`` and ``matched_pattern`` — diagnostics
    surfaced in audit logs when an LLM second pass is triggered.

All retained verbatim.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# ── Category id constants ────────────────────────────────────────────────────
#   These mirror the primary-key values in the `categories` table so that the
#   mapping stays self-documenting.  When a new section is added to the DB,
#   add its constant and rules below.

CAT_LITERATURE_ARABIC: int = 1
"""أدب وروايات عربية — Arabic literature & fiction."""

CAT_SELF_DEVELOPMENT: int = 2
"""تطوير الذات والنجاح — Self-help & personal development."""

CAT_ISLAMIC_STUDIES: int = 3
"""الدراسات الإسلامية — Islamic studies, Fiqh, Hadith, Aqeedah."""

CAT_NATURAL_SCIENCES: int = 4
"""العلوم الطبيعية — Physics, Chemistry, Biology, General science."""

CAT_HISTORY_GEOGRAPHY: int = 5
"""التاريخ والجغرافيا — History, Civilisation, Geography."""

CAT_ECONOMICS_BUSINESS: int = 6
"""الاقتصاد والأعمال — Economics, Finance, Trade, Management."""

CAT_MEDICINE_HEALTH: int = 7
"""الطب والصحة — Medicine, Health, Nutrition."""

CAT_COMPUTING_TECHNOLOGY: int = 8
"""الحاسوب والتقنية — Programming, Computer science, Cyber-security, Tech."""

CAT_LANGUAGES_EDUCATION: int = 9
"""اللغات والتعليم — Languages, English, Education."""

CAT_TRANSLATED_WORLD_FICTION: int = 10
"""روايات عالمية مترجمة — Translated world fiction (default fallback)."""

# Categories that represent "no real match was found" — callers may choose
# to invoke the LLM categorisation path when the result is uncertain.
UNCERTAIN_CATEGORY_IDS: frozenset[int] = frozenset({CAT_TRANSLATED_WORLD_FICTION})


# ── Result dataclass ─────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class CategoryResult:
    """Structured output from :func:`guess_category_result`.

    Attributes
    ----------
    category_id:
        The matched category id (1–10), or ``None`` when input was empty.
    confident:
        ``True`` when a keyword rule fired explicitly.
        ``False`` when the result is the default fallback bucket
        (:data:`CAT_TRANSLATED_WORLD_FICTION`), meaning heuristics found no
        clear match and an LLM second-pass may be warranted.
    matched_pattern:
        The raw regex pattern string that triggered the match, or ``None``
        when the result is the fallback / empty-input case.  Useful for
        debugging and audit logs.

    """

    category_id: int | None
    confident: bool
    matched_pattern: str | None


# ── Compiled keyword → category map ─────────────────────────────────────────
#
# Design notes
# ~~~~~~~~~~~~
# * Each key is a compiled ``re.Pattern`` for performance (patterns are built
#   once at import time, not on every call).
# * Patterns are intentionally broad Arabic roots / stems rather than fully
#   vowelled words so they match variant spellings and partial inflections.
# * Order matters for the early-exit loop below: more specific / unambiguous
#   patterns are placed before broader ones.
# * The legacy ``KEYWORD_CATEGORY_MAP`` from ``services/uploader.py`` is
#   faithfully preserved and extended with additional synonyms extracted from
#   domain knowledge of the Zamzam Library catalogue.

_RAW_RULES: list[tuple[str, int]] = [
    # ── 3: Islamic studies (checked early — highly specific vocabulary) ──────
    (
        r"إسلام|فقه|حديث|عقيدة|شريعة|تفسير|قرآن|سيرة\s+نبوية"
        r"|صلاة|زكاة|حج|صيام|سنة\s+نبوية",
        CAT_ISLAMIC_STUDIES,
    ),
    # ── 4: Natural sciences ──────────────────────────────────────────────────
    (
        r"فيزياء|كيمياء|أحياء|علوم\s+طبيعية|بيولوجيا|جيولوجيا"
        r"|فلك|رياضيات|إحصاء|هندسة\s+(?:كيميائية|مدنية|ميكانيكية)",
        CAT_NATURAL_SCIENCES,
    ),
    # ── 7: Medicine & health (before economics to avoid "غذاء" ambiguity) ────
    (
        r"طب|صحة|غذاء|تغذية|دواء|مرض|جراحة|نفسية\s+(?:علاجية|سريرية)"
        r"|صيدلة|تمريض|أمراض|علاج",
        CAT_MEDICINE_HEALTH,
    ),
    # ── 8: Computing & technology ────────────────────────────────────────────
    (
        r"برمجة|حاسوب|أمن\s+(?:معلومات|سيبراني|شبكات)|تقنية|ذكاء\s+اصطناعي"
        r"|شبكات|قواعد\s+بيانات|تطوير\s+(?:ويب|تطبيقات)|خوارزميات"
        r"|لينكس|سوفتوير|هاردوير",
        CAT_COMPUTING_TECHNOLOGY,
    ),
    # ── 6: Economics & business ──────────────────────────────────────────────
    (
        r"اقتصاد|مال|تجارة|إدارة|تسويق|محاسبة|استثمار|بورصة"
        r"|ريادة\s+أعمال|مشروع|ميزانية|موارد\s+بشرية",
        CAT_ECONOMICS_BUSINESS,
    ),
    # ── 9: Languages & education ─────────────────────────────────────────────
    (
        r"لغة|إنجليزي|فرنسي|ألماني|تعليم|تربية|مناهج|تدريس"
        r"|نحو|صرف|بلاغة|أسلوب\s+كتابة|دراسة",
        CAT_LANGUAGES_EDUCATION,
    ),
    # ── 5: History & geography ───────────────────────────────────────────────
    (
        r"تاريخ|حضارة|جغرافيا|آثار|قديم|عصور|إمبراطورية"
        r"|معركة|حرب\s+عالمية|دولة\s+(?:عثمانية|إسلامية|رومانية)",
        CAT_HISTORY_GEOGRAPHY,
    ),
    # ── 2: Self-help & personal development ─────────────────────────────────
    (
        r"نفس|ذات|نجاح|عادات|تحفيز|قيادة|إنتاجية|وقت"
        r"|شخصية|ثقة\s+بالنفس|إيجابية|أهداف|سعادة",
        CAT_SELF_DEVELOPMENT,
    ),
    # ── 1: Arabic literature & fiction (broad; kept last among specifics) ────
    (
        r"رواية|قصة|أدب|شعر|مسرح|نثر|ديوان|خيال"
        r"|فانتازيا|بوليسي|تشويق|أقصوصة|ملحمة",
        CAT_LITERATURE_ARABIC,
    ),
]

# Compile once at import time for maximum runtime performance.
_COMPILED_RULES: list[tuple[re.Pattern[str], int, str]] = [
    (re.compile(pattern, re.IGNORECASE), cat_id, pattern) for pattern, cat_id in _RAW_RULES
]


# ── Public API ───────────────────────────────────────────────────────────────


def guess_category(text: str) -> int | None:
    """Return the most likely category id for *text*.

    Returns None when the input is empty / whitespace-only.

    The function scans the compiled keyword rules in priority order and
    returns the category id of the **first** matching rule.  If no rule
    matches, it returns the default fallback category
    (:data:`CAT_TRANSLATED_WORLD_FICTION`, id ``10``).

    This is a **pure** function: it is deterministic, has no side-effects,
    and depends only on its argument.

    Parameters
    ----------
    text:
        Concatenated searchable text for a book (title + description, or
        any relevant string).  May be Arabic, English, or mixed.

    Returns
    -------
    int | None
        A category id (1–10 in the current catalogue), or ``None`` when
        *text* is empty.

    Examples
    --------
    >>> guess_category("رواية بوليسية مثيرة")
    1
    >>> guess_category("مقدمة في البرمجة بلغة Python")
    8
    >>> guess_category("كتاب غير معروف")
    10
    >>> guess_category("   ") is None
    True

    """
    return guess_category_result(text).category_id


def guess_category_result(text: str) -> CategoryResult:
    """Return a CategoryResult for *text* with confidence and matched pattern.

    Use this function when the caller needs to decide whether to invoke an
    LLM second-pass (e.g. when ``confident`` is ``False``).

    Parameters
    ----------
    text:
        Concatenated searchable text for a book.

    Returns
    -------
    CategoryResult
        ``category_id=None, confident=False, matched_pattern=None``
            when *text* is empty.
        ``category_id=<id>, confident=True, matched_pattern=<pattern>``
            when a keyword rule fired.
        ``category_id=CAT_TRANSLATED_WORLD_FICTION, confident=False,
        matched_pattern=None``
            when no rule matched (default fallback bucket).

    Examples
    --------
    >>> r = guess_category_result("رواية بوليسية مثيرة")
    >>> r.category_id, r.confident
    (1, True)

    >>> r = guess_category_result("كتاب غير معروف")
    >>> r.category_id, r.confident
    (10, False)

    >>> guess_category_result("   ").category_id is None
    True

    """
    if not text or not text.strip():
        return CategoryResult(category_id=None, confident=False, matched_pattern=None)

    normalised = text.strip()

    for pattern, cat_id, raw_pattern in _COMPILED_RULES:
        if pattern.search(normalised):
            return CategoryResult(
                category_id=cat_id,
                confident=True,
                matched_pattern=raw_pattern,
            )

    # Legacy behaviour: return the "translated world fiction" default bucket.
    return CategoryResult(
        category_id=CAT_TRANSLATED_WORLD_FICTION,
        confident=False,
        matched_pattern=None,
    )


def needs_llm_categorization(text: str) -> bool:
    """Return True when a confident keyword match was not found.

    An LLM second-pass is recommended in this case.

    This is a thin convenience wrapper over :func:`guess_category_result`
    designed for use in the AI-enrichment pipeline::

        if needs_llm_categorization(title + " " + description):
            llm_result = await llm_port.generate_chat_reply(...)

    Parameters
    ----------
    text:
        Concatenated searchable text for a book.

    Returns
    -------
    bool

    """
    result = guess_category_result(text)
    # Empty input or uncertain fallback both warrant an LLM pass.
    return not result.confident
