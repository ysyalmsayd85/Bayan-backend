"""presentation/cards/book_card.py.

──────────────────────────────────────────────────────────────────────────────
Unified Book "info card" (البطاقة التعريفية).

ONE renderer for a book, reused by every surface — delivery (outbox consumer),
category browse, and search results — so a book looks identical everywhere
(Phase C: coherence). Pure presentation: takes a domain ``Book`` and returns a
ready-to-send caption + inline keyboard. No I/O, no repos.

Buttons
───────
• 📥 تحميل           → BookActionCallback(action="download", book_id=…)
• 📂 تصفّح هذا القسم  → CategoryActionCallback(action="browse", cat_id=…)

Telegram caption hard-limit is 1024 chars, so the description is truncated.
"""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from domain.entities.book import Book
from presentation.telegram.handlers.callbacks import (
    BookActionCallback,
    CategoryActionCallback,
)

# Keep the whole caption comfortably under Telegram's 1024-char limit.
_MAX_DESC_CHARS: int = 400


def _truncate(text: str | None, limit: int = _MAX_DESC_CHARS) -> str:
    cleaned = (text or "").strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit].rstrip() + "…"


def build_book_card(
    book: Book,
    *,
    category_name: str | None = None,
    header: str | None = None,
    include_download: bool = True,
) -> tuple[str, InlineKeyboardMarkup | None]:
    """Render *book* into an (HTML caption, inline keyboard) pair.

    Parameters
    ----------
    ──────────
    book:
        The book entity to render a card for.
    category_name:
        Resolved category label to show on the card. Omitted when ``None``.
    header:
        Optional first line (e.g. a delivery banner "وصل كتابك! 🎉").
    include_download:
        When ``True`` and the book has a file handle, add a download button.

    """
    lines: list[str] = []
    if header:
        lines.append(header)
        lines.append("")

    lines.append(f"📖 <b>{book.title}</b>")
    if book.author:
        lines.append(f"✍️ {book.author}")
    if category_name:
        lines.append(f"📂 {category_name}")
    if book.pub_year:
        lines.append(f"📅 {book.pub_year}")

    description = _truncate(book.description)
    if description:
        lines.append("")
        lines.append(description)

    caption = "\n".join(lines)

    rows: list[list[InlineKeyboardButton]] = []
    if include_download and (book.file_url or book.file_id):
        rows.append(
            [
                InlineKeyboardButton(
                    text="📥 تحميل",
                    callback_data=BookActionCallback(action="download", book_id=int(book.id)).pack(),
                )
            ]
        )
    if book.category_id:
        rows.append(
            [
                InlineKeyboardButton(
                    text="📂 تصفّح هذا القسم",
                    callback_data=CategoryActionCallback(action="browse", cat_id=int(book.category_id)).pack(),
                )
            ]
        )

    keyboard = InlineKeyboardMarkup(inline_keyboard=rows) if rows else None
    return caption, keyboard
