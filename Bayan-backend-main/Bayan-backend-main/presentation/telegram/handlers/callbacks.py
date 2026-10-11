"""presentation/handlers/callbacks.py.

──────────────────────────────────────────────────────────────────────────────
Typed CallbackData classes — single source of truth for ALL inline keyboard
callback payloads in the Zamzam library bot.

Why typed CallbackData?
────────────────────────
Raw ``callback_data`` strings (e.g. ``"book:request:42"``) break silently when
fields are added, reordered, or mistyped — you discover the bug at runtime from
a user report.  Aiogram v3's ``CallbackData`` factory:

  • Serialises / deserialises the payload deterministically.
  • Lets filters use ``MyCallback.filter(F.action == "request")`` instead of
    fragile string-split guards.
  • Gives mypy full visibility into every callback field.

Phase 1 additions
─────────────────
• ``RequestBookCallback`` — fired when the user presses the
  "📬 إرسال الحصادة للبحث" button on a zero-results search response.
  Carries a truncated query string (max 40 chars) so the harvester knows
  what to search for externally.

IMPORTANT — Magic Filter syntax (aiogram v3)
─────────────────────────────────────────────
When filtering on a specific field value inside a callback, ALWAYS use
Magic Filters syntax:

    BookActionCallback.filter(F.action == "download")   ✅ CORRECT
    BookActionCallback.filter(action="download")        ❌ AttributeError in v3

Byte budgets (Telegram hard limit: 64 bytes)
─────────────────────────────────────────────
BookActionCallback     — prefix "bk"       + action (max 12) + book_id (max 10) ≈ 26 bytes ✓
CategoryActionCallback — prefix "cat"      + action (max 10) + cat_id  (max  6) ≈ 21 bytes ✓
NavigationCallback     — prefix "nav"      + destination (max 20)               ≈ 24 bytes ✓
SearchPageCallback     — prefix "sp"       + query_hash (8)  + page   (max  4)  ≈ 16 bytes ✓
RequestBookCallback    — prefix "req_book" + query (max 40)                     ≈ 50 bytes ✓
"""

from __future__ import annotations

from aiogram.filters.callback_data import CallbackData

__all__ = [
    "BookActionCallback",
    "CategoryActionCallback",
    "NavigationCallback",
    "RequestBookCallback",
    "SearchPageCallback",
]

# ── Maximum query length stored in RequestBookCallback payload ────────────────
# Telegram caps callback_data at 64 bytes total.
# prefix "req_book:" = 9 bytes, separator ":" = 1 byte → 54 bytes remaining.
# We use 40 chars to stay safely under the limit even with multi-byte Arabic.
REQUEST_BOOK_QUERY_MAX_LEN: int = 40


# ── Book actions ──────────────────────────────────────────────────────────────


class BookActionCallback(CallbackData, prefix="bk"):
    """Fired by inline buttons attached to a book search result card.

    Fields
    ──────
    action
        What the user wants to do with this book.

        Defined values:
        ``"request"``   — submit a harvest request via ``RequestBookUseCase``.
        ``"download"``  — send the book file (if already available).
        ``"details"``   — show extended metadata / description.
        ``"similar"``   — search for similar books by same author / category.

    book_id
        Integer primary key of the target book (``Book.id``).
        Handlers convert this to ``BookId(book_id)`` before calling use cases.

    Usage (Magic Filter — aiogram v3)
    ─────────────────────────────────
        @router.callback_query(BookActionCallback.filter(F.action == "download"))
        async def handle_download(cb, callback_data: BookActionCallback): ...
    """

    action: str
    book_id: int


# ── Category navigation ───────────────────────────────────────────────────────


class CategoryActionCallback(CallbackData, prefix="cat"):
    """Fired by inline buttons in the category browser / filter UI.

    Fields
    ──────
    action
        ``"browse"``  — list books in this category (triggers a search by cat).
        ``"filter"``  — apply this category as a search filter and re-run the
                        last query with the new constraint.
        ``"back"``    — navigate to the parent category (cat_id = parent_id).

    cat_id
        Integer primary key of the target ``Category`` node.
        Use ``cat_id = 0`` as a sentinel for "all categories" / root browse.
    """

    action: str
    cat_id: int


# ── General navigation ────────────────────────────────────────────────────────


class NavigationCallback(CallbackData, prefix="nav"):
    """Fired by general-purpose navigation buttons (main menu, help, back, etc.).

    Fields
    ──────
    destination
        Logical screen name:
        ``"main_menu"``    — go back to the /start welcome + keyboard.
        ``"help"``         — show the /help guide.
        ``"search"``       — prompt the user to enter a search query.
        ``"categories"``   — open the category browser root.
        ``"chat"``         — enter free-chat mode with Zamzam.
        ``"request_book"`` — prompt the user to enter a book request.
    """

    destination: str


# ── Search result pagination ──────────────────────────────────────────────────


class SearchPageCallback(CallbackData, prefix="sp"):
    """Fired by «السابق» / «التالي» pagination buttons on search result pages.

    Fields
    ──────
    query_hash
        First 8 hex chars of MD5(original query string) — enough to re-identify
        the search without storing the full query in the 64-byte payload.
    page
        Zero-based page index.
    """

    query_hash: str  # 8-char hex — fits comfortably in the byte budget
    page: int


# ── Harvest / Queue request (Phase 1) ─────────────────────────────────────────


class RequestBookCallback(CallbackData, prefix="req_book"):
    """Fired when the user presses "📬 إرسال الحصادة للبحث" on a zero-results.

    search card.

    This tells ``book_action_handler`` to call ``RequestBookUseCase`` and
    enqueue an external harvest job in ``DailyQueueRepo``.

    Fields
    ──────
    query
        The original search string entered by the user, truncated to
        ``REQUEST_BOOK_QUERY_MAX_LEN`` (40 chars) so the total payload stays
        safely within Telegram's 64-byte callback_data limit.

        Callers MUST use the module-level helper ``make_request_book_callback``
        which applies the truncation automatically.

    Usage (aiogram v3)
    ──────────────────
        @router.callback_query(RequestBookCallback.filter())
        async def handle_harvest_request(cb, callback_data: RequestBookCallback):
            query = callback_data.query
            ...
    """

    query: str


def make_request_book_callback(query: str) -> RequestBookCallback:
    """Safe constructor for ``RequestBookCallback`` that enforces the query.

    length limit to prevent Telegram from rejecting the callback payload.

    Parameters
    ----------
    query:
        Raw search string from the user.  Truncated to
        ``REQUEST_BOOK_QUERY_MAX_LEN`` characters if longer.

    Returns
    -------
    RequestBookCallback
        Ready to call ``.pack()`` on.

    """
    truncated = query[:REQUEST_BOOK_QUERY_MAX_LEN]
    return RequestBookCallback(query=truncated)
