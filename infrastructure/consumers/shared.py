"""Shared utilities for notification delivery consumers.

Extracted from redis_stream_consumer.py and outbox_delivery_consumer.py
to eliminate code duplication (Stage 3.5).
"""

from __future__ import annotations

import logging

from aiogram.types import InlineKeyboardMarkup

from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.book_request_repo import BookRequestRepo
from application.ports.repositories.category_repo import CategoryRepo
from domain.entities.book_request import RequestStatus
from presentation.cards.book_card import build_book_card
from shared.ids import BookId, UserId
from shared.result import Err

logger = logging.getLogger(__name__)


class RateLimitedError(Exception):
    """Raised when Telegram API returns a rate-limit retry-after."""

    def __init__(self, retry_after: float) -> None:
        super().__init__(f"rate-limited; retry after {retry_after}s")
        self.retry_after = retry_after


def build_caption(title: str, author: str) -> str:
    """Build the Telegram message caption for a delivered book."""
    return (
        f"📖 <b>{title}</b>\n"
        f"✍️ {author}\n\n"
        "\u0648\u0635\u0644 \u0643\u062a\u0627\u0628\u0643 \u0627\u0644\u0644\u064a \u0637\u0644\u0628\u062a\u0647! \u0647\u0646\u064a\u0626\u0627 \u0644\u0643 \u0628\u0627\u0644\u0642\u0631\u0627\u0621\u0629 \u0648\u0627\u0644\u0627\u0633\u062a\u0645\u062a\u0627\u0639 \u0628\u0627\u0644\u0639\u0644\u0645"
    )


async def build_delivery_card(
    book_repo: BookRepo | None,
    category_repo: CategoryRepo | None,
    *,
    book_id: int,
    fallback_title: str,
    fallback_author: str,
    header: str,
) -> tuple[str, InlineKeyboardMarkup | None]:
    """Build a rich delivery card with inline keyboard (or plain caption fallback)."""
    plain = f"{header}\n\n{build_caption(fallback_title, fallback_author)}"

    if book_repo is None:
        return plain, None

    book_res = await book_repo.get_by_id(BookId(book_id))
    if isinstance(book_res, Err):
        logger.warning(
            "[consumer] card: could not load book_id=%d (%s) — plain caption", book_id, book_res.unwrap_err()
        )
        return plain, None
    book = book_res.unwrap()

    category_name: str | None = None
    if category_repo is not None and book.category_id:
        cat_res = await category_repo.get_by_id(book.category_id)
        if not isinstance(cat_res, Err):
            category_name = cat_res.unwrap().name

    return build_book_card(book, category_name=category_name, header=header, include_download=False)


async def mark_request_fulfilled(
    request_repo: BookRequestRepo,
    user_id: UserId,
    book_id: BookId,
    *,
    log_prefix: str = "[consumer]",
) -> None:
    """Mark a book request as FULFILLED if it exists and is not already terminal."""
    found = await request_repo.find_by_user_and_book(user_id, book_id)
    if isinstance(found, Err):
        logger.warning(
            "%s could not load request user=%s book=%s: %s", log_prefix, str(user_id), str(book_id), found.unwrap_err()
        )
        return
    request = found.unwrap()
    if request is None or request.status.is_terminal:
        return
    save_result = await request_repo.save(request.with_status(RequestStatus.FULFILLED))
    if isinstance(save_result, Err):
        logger.warning(
            "%s failed to mark request FULFILLED user=%s book=%s: %s",
            log_prefix,
            str(user_id),
            str(book_id),
            save_result.unwrap_err(),
        )
