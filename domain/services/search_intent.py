"""Pure domain service: classifies search queries into structured intent.

domain/services/search_intent.py
Classifies a free-text search query into a structured intent so that
upstream query-builders can choose the right search strategy.

Zero external dependencies — only stdlib ``re`` and ``enum``.

Phase 1 changes
───────────────
• Added ``SearchIntent.RECOMMENDATION`` for queries like
  "اقترح كتب عن العادات" / "recommend books about habits".
• Tightened ``_TITLE_SIGNALS`` and ``_AUTHOR_SIGNALS`` so they do NOT fire on
  pure recommendation phrasing.
• Added ``_RECOMMENDATION_SIGNALS`` checked after structural signals but
  before the BROAD fallback.

Phase 3 additions
─────────────────
• ``is_book_search`` — fast boolean helper used by the chat handler to decide
  whether to route a message to the book-search pipeline or the conversational
  AI path.

PHASE 2 VERIFICATION
────────────────────
File reviewed; no structural changes required at this phase.

Radon flags ``parse_search_intent`` at rank B(10) — borderline.  The roadmap
defers complexity reduction here because the function is a flat decision
table over five regex flags; refactoring it now would just rename the cases
without simplifying control flow.  Phase 6 will revisit if the
``chat_use_case`` consumer needs additional discriminators.

DC-Cluster 7 NOTE
─────────────────
Vulture flags ``SearchIntentResult.is_conversational`` as unused.  It IS
populated by ``classify_message`` (see the module body) but never consumed
because no caller reads ``.is_conversational`` yet.  Phase 6's
``chat_use_case._detect_route`` will consume it, replacing the parallel
rule-based duplicate currently in ``chat_handler._is_recommendation_intent``.
Retained verbatim.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum, auto

# ── Intent vocabulary ────────────────────────────────────────────────────────


class SearchIntent(Enum):
    """High-level intent categories for a library search query.

    Members
    -------
    TITLE_ONLY:
        The user is explicitly searching by book title.
    AUTHOR_ONLY:
        The user is explicitly searching by author / contributor name.
    CATEGORY_ONLY:
        The user is browsing / filtering by library section.
    TITLE_AND_AUTHOR:
        The query contains cues for both title and author.
    RECOMMENDATION:
        The user wants a curated recommendation / list suggestion, not a
        lookup of a specific known book.  The AI librarian handles this intent.
    BROAD:
        No dominant structural cue detected; treat as a full-text / fuzzy
        search across all indexed fields.
    """

    TITLE_ONLY = auto()
    AUTHOR_ONLY = auto()
    CATEGORY_ONLY = auto()
    TITLE_AND_AUTHOR = auto()
    RECOMMENDATION = auto()
    BROAD = auto()


# ── Routing dataclass ────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class SearchIntentResult:
    """Structured result returned by :func:`classify_message`.

    Attributes
    ----------
    intent:
        The classified :class:`SearchIntent`.
    is_book_search:
        ``True`` when the intent maps to a database book search
        (TITLE_ONLY, AUTHOR_ONLY, CATEGORY_ONLY, TITLE_AND_AUTHOR, BROAD).
        ``False`` for RECOMMENDATION — those are handled by the AI librarian.
    is_conversational:
        ``True`` when the query should be forwarded to the conversational LLM
        path rather than the book-search pipeline.

    """

    intent: SearchIntent
    is_book_search: bool
    is_conversational: bool


# ── Heuristic patterns ───────────────────────────────────────────────────────
#
# Each pattern is checked in order; the FIRST match wins (early-exit).
# Arabic signals are prioritised because the primary corpus is Arabic.

_AUTHOR_SIGNALS: re.Pattern[str] = re.compile(
    r"""
    مؤلف           # "author" (noun)
    | للكاتب        # "by the writer"
    | للمؤلف        # "by the author"
    | بقلم          # "written by" / "penned by"
    | كتبه          # "written by him"
    | كتبت          # "wrote" (verb, feminine)
    | تأليف         # "authorship / composed by"
    | by\s+author   # English fallback
    | author\s*:    # English fallback with colon
    | written\s+by  # English fallback
    """,
    re.VERBOSE | re.IGNORECASE,
)

_TITLE_SIGNALS: re.Pattern[str] = re.compile(
    r"""
    كتاب\s+(?:بعنوان|اسمه|يسمى)         # "a book titled / named"
    | بعنوان                             # "entitled"
    | عنوان\s+الكتاب                     # "book title"
    | title\s*:                          # English fallback with colon
    | book\s+(?:titled|called|named)     # English fallback
    """,
    re.VERBOSE | re.IGNORECASE,
)

_CATEGORY_SIGNALS: re.Pattern[str] = re.compile(
    r"""
    قسم             # "section / category"
    | تصنيف         # "classification"
    | فئة           # "category / class"
    | نوع\s+الكتب   # "book type"
    | category\s*:  # English fallback
    | section\s*:   # English fallback
    | genre\s*:     # English fallback
    """,
    re.VERBOSE | re.IGNORECASE,
)

# ── Recommendation signals ───────────────────────────────────────────────────
# These match queries where the user wants suggestions/curation,
# NOT a lookup of a specific known book.

_RECOMMENDATION_SIGNALS: re.Pattern[str] = re.compile(
    r"""
    اقترح           # "suggest"
    | اقتراح        # "suggestion"
    | رشّح           # "recommend"
    | رشح           # "recommend" (without shadda)
    | توصية         # "recommendation"
    | توصيات        # "recommendations"
    | أنصح          # "I advise"
    | انصح          # "advise"
    | كتب\s+عن      # "books about"
    | كتب\s+في      # "books in / on"
    | كتب\s+تتحدث   # "books that talk about"
    | أفضل\s+كتب    # "best books"
    | أحسن\s+كتب    # "best books" (Gulf dialect)
    | قوائم\s+كتب   # "book lists"
    | قائمة\s+كتب   # "book list"
    | ماذا\s+أقرأ   # "what should I read"
    | ماذا\s+تنصح   # "what do you recommend"
    | recommend     # English
    | suggest       # English
    | books?\s+(?:about|on|for)  # "books about/on/for"
    | best\s+books? # "best books"
    """,
    re.VERBOSE | re.IGNORECASE,
)

# ── Conversational / chit-chat signals ───────────────────────────────────────
# Matches greetings, thanks, and general questions that are clearly NOT
# a book search or recommendation.  Used by ``classify_message`` to route
# directly to the chat LLM without running the book-search pipeline.

_CONVERSATIONAL_SIGNALS: re.Pattern[str] = re.compile(
    r"""
    ^(?:
      مرحبا?          # "hello / hi"
    | أهلا?           # "welcome / hello"
    | السلام          # "peace be upon you"
    | صباح            # "good morning"
    | مساء            # "good evening"
    | شكرا?           # "thank you"
    | شكراً           # "thank you" (with tanwin)
    | كيف\s+حالك?     # "how are you"
    | كيف\s+الحال     # "how are you"
    | ما\s+اسمك       # "what is your name"
    | من\s+أنت        # "who are you"
    | hello           # English greeting
    | hi\b            # English greeting
    | hey\b           # English greeting
    | thanks?         # English thanks
    | thank\s+you     # English thanks
    | how\s+are\s+you # English greeting
    )
    """,
    re.VERBOSE | re.IGNORECASE,
)

# ── Explicit search signals (user knows the exact book/author name) ──────────
# "ابحث عن", "دور على", "أريد كتاب X", "أبغى كتاب X"

_EXPLICIT_SEARCH_SIGNALS: re.Pattern[str] = re.compile(
    r"""
    ابحث\s+عن      # "search for"
    | دور\s+على    # "look for"  (Gulf)
    | أريد\s+كتاب  # "I want book"
    | أبغى\s+كتاب  # "I want book" (Gulf)
    | ابغى\s+كتاب  # "I want book" (Gulf informal)
    | أبغا\s+كتاب  # variant
    | ابغا\s+كتاب  # variant
    | find\s+book  # English
    | search\s+for # English
    | look\s+for   # English
    """,
    re.VERBOSE | re.IGNORECASE,
)

# Intents that map to a book-database search (vs. AI librarian / chat).
_BOOK_SEARCH_INTENTS: frozenset[SearchIntent] = frozenset(
    {
        SearchIntent.TITLE_ONLY,
        SearchIntent.AUTHOR_ONLY,
        SearchIntent.CATEGORY_ONLY,
        SearchIntent.TITLE_AND_AUTHOR,
        SearchIntent.BROAD,
    }
)


# ── Public API ───────────────────────────────────────────────────────────────


def parse_search_intent(query: str) -> SearchIntent:
    """Classify *query* into a :class:`SearchIntent` using pure regex heuristics.

    The function is deliberately simple and fast — it is intended as a
    first-pass classifier, not a full NLP pipeline.  Downstream services may
    override the result when they have richer signals (e.g. structured filters
    already present in the request).

    Parameters
    ----------
    query:
        The raw string entered by the user.  May be Arabic, English, or mixed.

    Returns
    -------
    SearchIntent
        The best-matching intent.  Falls back to :attr:`SearchIntent.BROAD`
        when no structural cue is detected.

    Examples
    --------
    >>> parse_search_intent("اقترح كتب عن العادات")
    <SearchIntent.RECOMMENDATION: 5>

    >>> parse_search_intent("كتب للكاتب نجيب محفوظ")
    <SearchIntent.AUTHOR_ONLY: 2>

    >>> parse_search_intent("كتاب بعنوان البؤساء")
    <SearchIntent.TITLE_ONLY: 1>

    >>> parse_search_intent("رواية خيال علمي")
    <SearchIntent.BROAD: 6>

    """
    if not query or not query.strip():
        return SearchIntent.BROAD

    has_author = bool(_AUTHOR_SIGNALS.search(query))
    has_title = bool(_TITLE_SIGNALS.search(query))
    has_category = bool(_CATEGORY_SIGNALS.search(query))
    has_recommend = bool(_RECOMMENDATION_SIGNALS.search(query))
    has_explicit = bool(_EXPLICIT_SEARCH_SIGNALS.search(query))

    # Structural cues win over recommendation cues.
    if has_author and has_title:
        return SearchIntent.TITLE_AND_AUTHOR
    if has_author:
        return SearchIntent.AUTHOR_ONLY
    if has_title or has_explicit:
        return SearchIntent.TITLE_ONLY
    if has_category:
        return SearchIntent.CATEGORY_ONLY

    # Recommendation: user wants suggestions, not a specific lookup.
    if has_recommend:
        return SearchIntent.RECOMMENDATION

    return SearchIntent.BROAD


def classify_message(message: str) -> SearchIntentResult:
    """Full routing classification for an incoming user message.

    Unlike :func:`parse_search_intent` (which is purely search-focused),
    this function also detects conversational messages (greetings, chit-chat)
    and populates the routing flags so the Telegram handler can dispatch
    to the correct pipeline without additional logic.

    Parameters
    ----------
    message:
        Raw user message from Telegram.

    Returns
    -------
    SearchIntentResult
        Frozen dataclass with ``intent``, ``is_book_search``, and
        ``is_conversational`` fields.

    Examples
    --------
    >>> r = classify_message("مرحبا")
    >>> r.is_conversational, r.is_book_search
    (True, False)

    >>> r = classify_message("كتب للكاتب نجيب محفوظ")
    >>> r.intent, r.is_book_search
    (<SearchIntent.AUTHOR_ONLY: 2>, True)

    >>> r = classify_message("اقترح كتب عن التنمية البشرية")
    >>> r.intent, r.is_conversational
    (<SearchIntent.RECOMMENDATION: 5>, False)

    """
    if not message or not message.strip():
        return SearchIntentResult(
            intent=SearchIntent.BROAD,
            is_book_search=False,
            is_conversational=False,
        )

    # Fast-path: conversational greetings / chit-chat.
    if _CONVERSATIONAL_SIGNALS.search(message.strip()):
        return SearchIntentResult(
            intent=SearchIntent.BROAD,
            is_book_search=False,
            is_conversational=True,
        )

    intent = parse_search_intent(message)

    return SearchIntentResult(
        intent=intent,
        is_book_search=intent in _BOOK_SEARCH_INTENTS,
        is_conversational=False,
    )


def is_book_search(message: str) -> bool:
    """Return True when *message* should be routed to book search.

    Equivalent to ``classify_message(message).is_book_search``.

    Parameters
    ----------
    message:
        Raw user message.

    Returns
    -------
    bool

    """
    return classify_message(message).is_book_search
