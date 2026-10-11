"""presentation/handlers/search_handler.py.

──────────────────────────────────────────────────────────────────────────────
Handler: Book Search (FSM State: SEARCH_QUERY)
مكتبة زمزم 📚.

Responsibility
──────────────
Listens for a free-text message when the user is in state ``SEARCH_QUERY``
(integer 10, defined in config/conv_states.py).

Flow
────
1. Read the user's query from ``message.text``.
2. Build a ``SearchBooksInput`` DTO and call ``search_uc()``.
3. On ``Ok``  → format and send the ranked book list (or a "not found" reply).
4. On ``Err`` → log the error and send a friendly error message.
5. Always clear the FSM state so the conversation doesn't get stuck.

Dependency Injection
─────────────────────
Uses typed ``bot.resolve(SearchBooksUseCase)`` via punq DI container
and used by the existing chat_handler / book_action_handler.
"""

from __future__ import annotations

import logging
from typing import cast

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramNetworkError
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from application.use_cases.search_books_use_case import (
    SearchBooksInput,
    SearchBooksUseCase,
)
from config.conv_states import SEARCH_QUERY
from domain.entities.book import Book

# Phase 13 Fix: استخدام DepsBot المكتوب بدلاً من الترقيع الديناميكي
from infrastructure.bootstrap import DepsBot
from presentation.telegram.handlers.callbacks import BookActionCallback

logger = logging.getLogger(__name__)

# ── Router ────────────────────────────────────────────────────────────────────
router: Router = Router(name="search")

# ── Formatting constants ──────────────────────────────────────────────────────
_MAX_DISPLAY: int = 10  # cap results shown in a single message
_BOOK_EMOJI: str = "📖"
_NOT_FOUND_MSG = "😔 ما لقيت أي كتاب يطابق بحثك.\n\nجرّب كلمة مختلفة، أو تواصل مع المشرف إذا تبي مساعدة. 🙏"
_ERROR_MSG = "⚠️ صار خطأ أثناء البحث. حاول مرة ثانية بعد شوي."


# ── Helpers ───────────────────────────────────────────────────────────────────


def _format_book(index: int, book: Book) -> str:
    """Return a single formatted line for one book result."""
    pub = f" ({book.pub_year})" if book.pub_year else ""
    return f"{_BOOK_EMOJI} {index}. <b>{book.title}</b>{pub}\n   ✍️ {book.author}"


def _build_results_message(books: list[Book], from_scraper: bool) -> str:
    """Assemble the full results message text."""
    lines = ["<b>📚 نتائج البحث:</b>\n"]
    for i, book in enumerate(books[:_MAX_DISPLAY], start=1):
        lines.append(_format_book(i, book))

    if from_scraper:
        lines.append("\n<i>🌐 بعض النتائج من مصادر خارجية.</i>")

    lines.append("\n<i>اضغط على أي كتاب بالأسفل لعرضه 👇</i>")
    return "\n".join(lines)


def _build_results_keyboard(books: list[Book]) -> InlineKeyboardMarkup | None:
    """One tappable button per result → routes to the unified book-view card.

    Section 9 (coherence): search results now mirror the category-browse UX —
    each book is a button firing ``BookActionCallback(action="view")``, the same
    entry point ``categories_handler`` uses, so both surfaces lead to the one
    shared book card rendered by ``book_action_handler._handle_view``.
    """
    rows: list[list[InlineKeyboardButton]] = []
    for i, book in enumerate(books[:_MAX_DISPLAY], start=1):
        book_id = getattr(book, "id", None)
        if book_id is None:
            continue
        label = f"{i}. {book.title}"
        if len(label) > 45:
            label = label[:42] + "…"
        try:
            data = BookActionCallback(action="view", book_id=int(book_id)).pack()
        except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
            logger.warning("[SearchHandler] failed packing view callback for %s: %s", book_id, exc)
            continue
        rows.append([InlineKeyboardButton(text=f"📖 {label}", callback_data=data)])

    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


# ── Handler (DC-1 Reanimation) ────────────────────────────────────────────────


@router.message(StateFilter(str(SEARCH_QUERY)), F.text)
async def handle_search_query(
    message: Message,
    state: FSMContext,
    bot: Bot,
) -> None:
    """Triggered when the user sends a text message while in ``SEARCH_QUERY`` state.

    Steps
    ─────
    1. Guard against empty / non-text input.
    2. Retrieve ``SearchBooksUseCase`` from the bot's DI dictionary.
    3. Execute the use-case and branch on Ok / Err.
    4. Clear FSM state unconditionally (success or failure).
    """
    query: str = (message.text or "").strip()

    # ── Guard: empty query ────────────────────────────────────────────────────
    if not query:
        await message.answer("🤔 أرسل كلمة أو عنوان للبحث عنه.")
        return

    user_id: int = message.from_user.id if message.from_user else 0
    logger.info("[SearchHandler] user_id=%d query=%r", user_id, query)

    # ── Resolve use-case from DI (Phase 13 Typed Wrapper) ─────────────────────
    # استخدام cast لضمان أن Mypy يتعرف على دالة get في DepsBot
    deps_bot = cast(DepsBot, bot)
    search_uc: SearchBooksUseCase | None = deps_bot.resolve(SearchBooksUseCase)

    if search_uc is None:
        logger.error("[SearchHandler] 'search_uc' not found in bot DI dictionary.")
        await message.answer(_ERROR_MSG)
        await state.clear()
        return

    # ── Execute ───────────────────────────────────────────────────────────────
    input_dto = SearchBooksInput(
        query=query,
        user_id=user_id,
        max_results=_MAX_DISPLAY,
    )

    result = await search_uc(input_dto)

    # ── Handle result ─────────────────────────────────────────────────────────
    try:
        if result.is_err():
            err = result.unwrap_err()
            logger.warning(
                "[SearchHandler] use-case returned Err for user_id=%d query=%r: %s",
                user_id,
                query,
                err,
            )
            await message.answer(_ERROR_MSG)
            return

        output = result.unwrap()
        books = output.books

        if not books:
            logger.info("[SearchHandler] no results for user_id=%d query=%r", user_id, query)
            await message.answer(_NOT_FOUND_MSG)
            return

        logger.info(
            "[SearchHandler] returning %d result(s) for user_id=%d query=%r (from_scraper=%s)",
            len(books),
            user_id,
            query,
            output.from_scraper,
        )
        reply_text = _build_results_message(books, output.from_scraper)
        reply_markup = _build_results_keyboard(books)
        await message.answer(reply_text, parse_mode="HTML", reply_markup=reply_markup)

    finally:
        # ── Always clear state ────────────────────────────────────────────────
        await state.clear()
        logger.debug("[SearchHandler] FSM state cleared for user_id=%d", user_id)
