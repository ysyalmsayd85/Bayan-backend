"""presentation/handlers/chat_handler.py.

──────────────────────────────────────────────────────────────────────────────
Handler: Catch-all plain-text message handler — زمزم's primary interface.
"""

from __future__ import annotations

import hashlib
import logging
from typing import cast

from aiogram import F, Router
from aiogram.enums import ChatAction
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramNetworkError
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from application.use_cases.chat_use_case import (
    ChatInput,
    ChatUseCase,
)
from application.use_cases.search_books_use_case import (
    SearchBooksInput,
    SearchBooksUseCase,
)
from domain.entities.book import Book
from infrastructure.bootstrap import DepsBot
from presentation.telegram.handlers.book_action_handler import build_book_card_keyboard
from presentation.telegram.handlers.callbacks import (
    SearchPageCallback,
    make_request_book_callback,
)
from shared.ids import UserId
from shared.result import Err, Ok
from shared.text_normalize import fold_arabic, sanitize_callback_query

logger = logging.getLogger(__name__)

# ── Module-level Router ────────────────────────────────────────────────────────
# REGISTER THIS ROUTER LAST in presentation/telegram/router.py
router: Router = Router(name="chat")

# ── Tuning ────────────────────────────────────────────────────────────────────
_MAX_SEARCH_RESULTS: int = 5

# Words that signal the user wants a SPECIFIC book lookup (not a recommendation)
_SEARCH_WORDS: tuple[str, ...] = (
    "كتاب",
    "رواية",
    "pdf",
    "ابغى",
    "ابغا",
    "أبي",
    "دور",
    "ابحث",
    "search",
    "find",
    "أريد كتاب",
    "أبغى كتاب",
)

# Words that signal a curation/recommendation request — handled by LLM, not DB
_RECOMMENDATION_WORDS: tuple[str, ...] = (
    "اقترح",
    "اقتراح",
    "رشح",
    "رشّح",
    "توصية",
    "توصيات",
    "أنصح",
    "انصح",
    "أفضل كتب",
    "أحسن كتب",
    "ماذا أقرأ",
    "ماذا تنصح",
    "recommend",
    "suggest",
    "books about",
    "best books",
)

# ── Zamzam persona strings ─────────────────────────────────────────────────────
# Phase 1: "searching my shelves" — shown immediately on search intent
_MSG_SEARCHING = "🔍 <i>لحظات، أبحث في رفوفي...</i>"

# Phase 1: zero-result message with harvest CTA
_MSG_NO_LOCAL_RESULTS = (
    "📚 بحثت لك في رفوفي، لكن ما وجدت الكتاب حالياً.\n\nهل تود أن أرسل الحصادة للبحث عنه في المصادر الخارجية وتوفيره لك؟"
)
_MSG_SEARCH_ERROR = "⚠️ صار خطأ وأنا أبحث — جرّب مرة ثانية بعد شوي 🙏"
_MSG_CHAT_ERROR = "⚠️ ما قدرت أرد الحين — جرّب مرة ثانية بعد شوي 🙏"
# CRIT-04: _MSG_SCRAPER_NOTE removed — was unused throughout this module.


# ── Intent helpers ─────────────────────────────────────────────────────────────


def _is_recommendation_intent(text: str) -> bool:
    """Return True when the user wants curated suggestions, not a specific book lookup."""
    norm = fold_arabic(text)
    return any(w in norm for w in _RECOMMENDATION_WORDS)


def _is_search_intent(text: str) -> bool:
    """Return True when the message looks like a specific book search.

    Recommendation intents are explicitly excluded so they route to ChatUseCase.
    """
    if _is_recommendation_intent(text):
        return False
    norm = fold_arabic(text)
    return any(w in norm for w in _SEARCH_WORDS)


# ── Book card formatter ────────────────────────────────────────────────────────


def _format_size_line(book: Book) -> str:
    """Return the file-size line for a book card, or empty string if absent."""
    if book.file_size_mb and book.file_size_mb > 0:
        return f"💾 <b>الحجم:</b> {book.file_size_mb:.1f} MB\n"
    return ""


def _format_year_line(book: Book) -> str:
    """Return the publication-year line for a book card, or empty string."""
    if book.pub_year:
        return f"📅 <b>السنة:</b> {book.pub_year}\n"
    return ""


def _format_description_snippet(book: Book) -> str:
    """Return a truncated description line for a book card, or empty string."""
    desc = (book.description or "").strip()
    if not desc:
        return ""
    if len(desc) > 120:
        desc = desc[:117] + "…"
    return f"\n📝 {desc}"


def _format_book_card(book: Book, index: int) -> str:
    """Render a single book as an HTML card string."""
    safe_title = book.title.replace("<", "").replace(">", "")
    safe_author = (book.author or "غير معروف").replace("<", "").replace(">", "")

    return (
        f"📖 <b>{index}. {safe_title}</b>\n"
        f"✍️ <b>المؤلف:</b> {safe_author}\n"
        f"{_format_year_line(book)}"
        f"{_format_size_line(book)}"
        f"{_format_description_snippet(book)}"
    )


def _search_results_header(query: str, count: int) -> str:
    """Render the header line shown above a list of search results."""
    return (
        f"🔍 <b>نتائج البحث عن «{query}»</b>\n"
        f"وجدت <b>{count}</b> كتاب{'اً' if count != 1 else ''} — اختر اللي يناسبك:\n"
        f"{'─' * 28}"
    )


def _build_pagination_keyboard(
    query: str,
    current_page: int,
    has_next: bool,
) -> InlineKeyboardMarkup | None:
    if current_page == 0 and not has_next:
        return None

    query_hash = hashlib.md5(query.encode(), usedforsecurity=False).hexdigest()[:8]
    buttons: list[InlineKeyboardButton] = []

    if current_page > 0:
        buttons.append(
            InlineKeyboardButton(
                text="◀️ السابق",
                callback_data=SearchPageCallback(
                    query_hash=query_hash,
                    page=current_page - 1,
                ).pack(),
            )
        )
    if has_next:
        buttons.append(
            InlineKeyboardButton(
                text="التالي ▶️",
                callback_data=SearchPageCallback(
                    query_hash=query_hash,
                    page=current_page + 1,
                ).pack(),
            )
        )

    return InlineKeyboardMarkup(inline_keyboard=[buttons]) if buttons else None


def _build_harvest_keyboard(query: str) -> InlineKeyboardMarkup:
    """Build inline keyboard for zero-result responses."""
    safe_query = sanitize_callback_query(query)
    if not safe_query:
        safe_query = query

    cb = make_request_book_callback(safe_query)
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📬 إرسال الحصادة للبحث",
                    callback_data=cb.pack(),
                )
            ]
        ]
    )


# ── Utility ────────────────────────────────────────────────────────────────────


def _book_has_file(book: Book) -> bool:
    if book.has_file:
        return True
    if book.file_size_mb and book.file_size_mb > 0:
        source = (book.source_url or "").lower()
        if not source.startswith("http://") and not source.startswith("https://"):
            return True
    return False


# ── Dependency helpers ─────────────────────────────────────────────────────────


def _get_search_uc(message: Message) -> SearchBooksUseCase | None:
    """C-3 Fix: Retrieve SearchBooksUseCase via typed DepsBot cast."""
    if message.bot is None:
        return None
    deps_bot = cast(DepsBot, message.bot)
    return deps_bot.resolve(SearchBooksUseCase)


def _get_chat_uc(message: Message) -> ChatUseCase | None:
    """C-3 Fix: Retrieve ChatUseCase via typed DepsBot cast."""
    if message.bot is None:
        return None
    deps_bot = cast(DepsBot, message.bot)
    return deps_bot.resolve(ChatUseCase)


# ── Main handler ───────────────────────────────────────────────────────────────


@router.message(F.text)
async def handle_text_message(message: Message, state: FSMContext | None = None) -> None:
    """Catch-all handler for every plain-text message."""
    # ── سطر الحماية: إذا المستخدم في حالة تسجيل طلب للحصادة، تجاهل الرسالة ──
    # C-7 Fix: Guard for FSMContext | None before calling .get_state()
    if state is not None and await state.get_state() is not None:
        return

    if message.from_user is None or not message.text:
        return

    user_id = message.from_user.id
    user_text = message.text.strip()

    if not user_text:
        return

    # ── Step 1: Typing indicator (non-blocking) ────────────────────────────────
    await _send_typing_action(message)

    # ── Step 2: Retrieve injected use cases (C-3 Fix: typed DepsBot) ──────────
    search_uc = _get_search_uc(message)
    chat_uc = _get_chat_uc(message)

    # ── Step 3: Route the message ──────────────────────────────────────────────
    if _is_recommendation_intent(user_text):
        # Recommendation: let Zamzam suggest 3 books via LLM (no local search)
        await _handle_chat(message, user_text, user_id, chat_uc)
    elif _is_search_intent(user_text) and search_uc is not None:
        # Specific book lookup: hit the local DB only
        await _handle_search(message, user_text, user_id, search_uc)
    else:
        # Casual conversation / complex academic question
        await _handle_chat(message, user_text, user_id, chat_uc)


async def _send_typing_action(message: Message) -> None:
    """Fire a TYPING chat action; log failures at debug level."""
    try:
        if message.bot:
            await message.bot.send_chat_action(
                chat_id=message.chat.id,
                action=ChatAction.TYPING,
            )
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.debug("[ChatHandler] send_chat_action failed: %s", exc)


# ── Search branch ──────────────────────────────────────────────────────────────


async def _handle_search(
    message: Message,
    query: str,
    user_id: int,
    search_uc: SearchBooksUseCase,
) -> None:
    """Execute ``SearchBooksUseCase`` (local DB only) and render book cards.

    Phase 1 zero-result path
    ────────────────────────
    If the local catalogue has no matching books, we do NOT fall back to
    ``ChatUseCase``.  Instead we send a friendly "not found" message with a
    single inline button: "📬 إرسال الحصادة للبحث" (``RequestBookCallback``).
    The user taps it → ``book_action_handler`` captures it → enqueues an
    external harvest job via ``RequestBookUseCase``.
    """
    logger.info("[ChatHandler] search intent — user_id=%d query=%.60s", user_id, query)

    # Phase 1: Immediate visible feedback ("searching my shelves...")
    await _send_searching_feedback(message)

    result = await search_uc(
        SearchBooksInput(
            query=query,
            user_id=user_id,
            max_results=_MAX_SEARCH_RESULTS,
        )
    )

    if isinstance(result, Err):
        logger.error(
            "[ChatHandler] SearchBooksUseCase failed for user_id=%d: %s",
            user_id,
            result.error,
        )
        await message.answer(_MSG_SEARCH_ERROR, parse_mode="HTML")
        return

    # C-4 Fix: use .unwrap() inside isinstance(result, Ok) guard
    if isinstance(result, Ok):
        output = result.unwrap()
        books = output.books
        safe_query = query.replace("<", "").replace(">", "")

        if not books:
            await _send_zero_result_response(message, query, safe_query)
        else:
            await _send_search_results(message, books, safe_query)


async def _send_searching_feedback(message: Message) -> None:
    """Send the 'searching my shelves' feedback message; silently swallow errors."""
    try:
        await message.answer(_MSG_SEARCHING, parse_mode="HTML")
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.debug("[ChatHandler] could not send searching feedback: %s", exc)


async def _send_zero_result_response(
    message: Message,
    query: str,
    safe_query: str,
) -> None:
    """Phase 1: Zero-result → harvest button (no AI fallback).

    CRIT-04 / WARN-05: sanitise query ONCE here; use safe_query for both
    the displayed message header AND the callback payload so that raw HTML
    characters cannot be injected into either surface.
    """
    logger.info(
        "[ChatHandler] no local results for query=%r — offering harvest button",
        query,
    )
    harvest_keyboard = _build_harvest_keyboard(safe_query)
    try:
        await message.answer(
            _MSG_NO_LOCAL_RESULTS,
            parse_mode="HTML",
            reply_markup=harvest_keyboard,
        )
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.error("[ChatHandler] failed to send zero-result harvest message: %s", exc)


async def _send_search_results(
    message: Message,
    books: list,
    safe_query: str,
) -> None:
    """Render the results header, individual book cards, and optional pagination."""
    # ── Header ─────────────────────────────────────────────────────────────────
    header_text = _search_results_header(safe_query, len(books))
    try:
        await message.answer(header_text, parse_mode="HTML")
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.warning("[ChatHandler] failed to send search header: %s", exc)

    # ── Book cards (one message per book) ──────────────────────────────────────
    for idx, book in enumerate(books, start=1):
        await _send_book_card(message, book, idx)

    # ── Pagination row ─────────────────────────────────────────────────────────
    if len(books) >= _MAX_SEARCH_RESULTS:
        await _send_pagination(message, safe_query)


async def _send_book_card(message: Message, book: Book, idx: int) -> None:
    """Render and send a single book card message."""
    card_text = _format_book_card(book, idx)
    keyboard = build_book_card_keyboard(
        book_id=int(book.id),
        has_file=_book_has_file(book),
    )
    try:
        await message.answer(
            card_text,
            parse_mode="HTML",
            reply_markup=keyboard,
        )
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.warning(
            "[ChatHandler] failed to send book card #%d (book_id=%s): %s",
            idx,
            book.id,
            exc,
        )


async def _send_pagination(message: Message, safe_query: str) -> None:
    """Send the pagination keyboard row if more results are available."""
    pagination = _build_pagination_keyboard(
        query=safe_query,
        current_page=0,
        has_next=True,
    )
    if pagination:
        try:
            await message.answer(
                "⬇️ شوف المزيد من النتائج:",
                parse_mode="HTML",
                reply_markup=pagination,
            )
        except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
            logger.warning("[ChatHandler] failed to send pagination: %s", exc)


# ── Chat / Recommendation branch ───────────────────────────────────────────────


async def _handle_chat(
    message: Message,
    text: str,
    user_id: int,
    chat_uc: ChatUseCase | None,
) -> None:
    """Pass the message to ``ChatUseCase`` and send Zamzam's reply.

    Handles both casual conversation AND recommendation requests.  When the
    route is "recommendation" the use-case's system prompt already carries the
    3-book directive, so no special treatment is needed here.
    """
    if chat_uc is None:
        logger.error("[ChatHandler] chat_uc not available — bot not fully initialised")
        await message.answer(
            "⚠️ زمزم مشغولة الحين — جرّب بعد قليل 🙏",
            parse_mode="HTML",
        )
        return

    logger.info("[ChatHandler] chat/recommendation route — user_id=%d msg=%.60s", user_id, text)

    result = await chat_uc(
        ChatInput(
            user_id=UserId(str(user_id)),
            message=text,
        )
    )

    if isinstance(result, Err):
        logger.error(
            "[ChatHandler] ChatUseCase failed for user_id=%d: %s",
            user_id,
            result.error,
        )
        await message.answer(_MSG_CHAT_ERROR, parse_mode="HTML")
        return

    # C-4 Fix: use .unwrap() inside isinstance(result, Ok) guard
    if isinstance(result, Ok):
        reply = result.unwrap().reply
        await _deliver_chat_reply(message, reply, user_id)


async def _deliver_chat_reply(message: Message, reply: str, user_id: int) -> None:
    """Send the LLM reply, falling back to plain text if HTML parsing fails."""
    try:
        await message.answer(reply, parse_mode="HTML")
    except (TelegramBadRequest, TelegramNetworkError):
        # HTML parsing might fail if the LLM returned stray angle brackets
        try:
            await message.answer(reply)
        except (TelegramNetworkError, TelegramAPIError) as exc:
            logger.error(
                "[ChatHandler] failed to deliver Zamzam reply to user_id=%d: %s",
                user_id,
                exc,
            )
