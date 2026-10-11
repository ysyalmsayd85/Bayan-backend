"""presentation/handlers/channel_listener_handler.py.

──────────────────────────────────────────────────────────────────────────────
Autonomous Channel Listener — aiogram v3 Handler (v2 — category-aware logs).

PURPOSE
───────
Subscribes to ``channel_post`` events from the configured Telegram
channel and feeds every PDF document into
:class:`IndexChannelDocumentUseCase`.  Realises the **"Autonomous
Indexer"** feature — admins simply upload books to a private channel,
and the bot:

  1. Auto-fetches canonical metadata (Google Books, Language Bridge).
  2. **🆕 Auto-classifies the book** into one of the 10 catalogue
     categories via the canonical
     ``domain.services.auto_categorize.guess_category_result``.
  3. Saves the Telegram ``file_id`` (no PDF bytes — Telegram stores
     the file).
  4. Notifies any users who already requested it.

EVENT FLOW
──────────

::

    Admin uploads "كتاب الحكمة - ابن سينا.pdf"  →  Telegram channel
              │
              ▼
    Telegram  →  POST /webhook  →  Dispatcher  →  channel_post update
              │
              ▼
    @router.channel_post(F.document)
        handle_channel_document(message)
              │
              ├─ Chat-ID filter (env CHANNEL_ID)
              ├─ PDF filter   (mime + extension)
              ├─ Build IndexChannelDocumentInput DTO  (fallback_category_id only)
              │
              ▼
    IndexChannelDocumentUseCase(input)
        ├─ Parse filename (NLP-mini)
        ├─ Resolve metadata (Language Bridge)
        ├─ 🆕 Auto-classify  (10 keyword rules)
        ├─ BookRepo.add(book, category_id=<auto>)   ← idempotent (SHA-256 hash)
        └─ NotifyUsersUseCase.execute(id)            ← background task

CONFIGURATION
─────────────
Environment variable:

  * ``CHANNEL_ID`` — Telegram numeric chat-id of the source channel.
                     Negative integer (e.g. ``-1001234567890``).  When
                     unset, the handler logs once and does nothing.
  * ``CHANNEL_DEFAULT_CATEGORY_ID`` — fallback category used ONLY when
                                       auto-classification returns
                                       ``None`` (empty text).  Defaults
                                       to ``10`` ("عام").

DEPENDENCIES
────────────
    * Retrieved from ``message.bot.resolve()`` (punq DI):
    - :class:`IndexChannelDocumentUseCase` (required)

If the use case is not wired, the handler logs a single ERROR and
returns — never crashes the dispatcher loop.

CLEAN ARCHITECTURE COMPLIANCE
─────────────────────────────
* Presentation layer — only knows about aiogram + use case DTO.
* No infrastructure, no domain logic, no SQL.
* Errors are swallowed and logged; the dispatcher must never see an
  unhandled exception from a channel post.
"""

from __future__ import annotations

import logging
import os
from typing import Any, Final

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramNetworkError
from aiogram.types import Document, Message

from application.use_cases.index_channel_document_use_case import (
    IndexChannelDocumentInput,
    IndexChannelDocumentUseCase,
)
from shared.errors import AppError

logger = logging.getLogger(__name__)

# ── Router ────────────────────────────────────────────────────────────────────
router: Router = Router(name="channel_listener")


# ══════════════════════════════════════════════════════════════════════════════
# Configuration (read once at import time — restart bot to change)
# ══════════════════════════════════════════════════════════════════════════════


def _read_channel_id_env() -> int | None:
    """Read ``CHANNEL_ID`` env var.  Returns None if missing or invalid."""
    raw = os.environ.get("CHANNEL_ID", "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        logger.error(
            "[ChannelListener] CHANNEL_ID env is not a valid integer: %r — channel indexing DISABLED.",
            raw,
        )
        return None


def _read_default_category() -> int:
    """Read ``CHANNEL_DEFAULT_CATEGORY_ID``; falls back to ``10`` (general).

    This value is the **fallback** used when auto-classification cannot
    pick a category (empty corpus).  When the classifier fires — even
    with low confidence — its result wins over this fallback.
    """
    raw = os.environ.get("CHANNEL_DEFAULT_CATEGORY_ID", "10").strip()
    try:
        return int(raw)
    except ValueError:
        logger.warning(
            "[ChannelListener] CHANNEL_DEFAULT_CATEGORY_ID=%r is not an integer; using default 10.",
            raw,
        )
        return 10


_CHANNEL_ID: Final[int | None] = _read_channel_id_env()
_DEFAULT_CATEGORY: Final[int] = _read_default_category()

# One-time bootstrap log
if _CHANNEL_ID is None:
    logger.warning(
        "[ChannelListener] CHANNEL_ID env var is NOT set — channel auto-indexing will not run.",
    )
else:
    logger.info(
        "[ChannelListener] watching channel_id=%d fallback_category_id=%d (auto-classifier active)",
        _CHANNEL_ID,
        _DEFAULT_CATEGORY,
    )


# ══════════════════════════════════════════════════════════════════════════════
# Pure helpers
# ══════════════════════════════════════════════════════════════════════════════


def _is_pdf_document(doc: Document) -> bool:
    """Return True iff *doc* is a PDF by mime-type OR filename suffix."""
    if doc.mime_type and doc.mime_type.lower() == "application/pdf":
        return True
    return bool(doc.file_name and doc.file_name.lower().endswith(".pdf"))


def _get_use_case(message: Message) -> IndexChannelDocumentUseCase | None:
    """Retrieve the :class:`IndexChannelDocumentUseCase` from punq DI."""
    bot: Any = message.bot
    try:
        return bot.resolve(IndexChannelDocumentUseCase)
    except (AttributeError, KeyError):
        if not _MISSING_UC_WARNED:
            logger.error(
                "[ChannelListener] IndexChannelDocumentUseCase is NOT wired in "
                "DI container — check infrastructure/bootstrap.py.",
            )
            _MISSING_UC_WARNED.add(True)
        return None


_MISSING_UC_WARNED: set[bool] = set()


# ══════════════════════════════════════════════════════════════════════════════
# Handler
# ══════════════════════════════════════════════════════════════════════════════


@router.channel_post(F.document)
async def handle_channel_document(message: Message) -> None:
    """Process one PDF posted to the watched channel.

    Filters applied in order — earliest reject wins:
      1. ``CHANNEL_ID`` must be configured (else no-op).
      2. ``message.chat.id`` must equal ``CHANNEL_ID``.
      3. ``message.document`` must exist and be a PDF.
      4. The DI container must hold a wired
         :class:`IndexChannelDocumentUseCase`.

    Any uncaught exception inside :meth:`execute` is logged but never
    propagates — the aiogram dispatcher continues serving other updates.
    """
    # ── Filter 1: CHANNEL_ID configured ───────────────────────────────────
    if _CHANNEL_ID is None:
        return

    # ── Filter 2: same channel ────────────────────────────────────────────
    if message.chat.id != _CHANNEL_ID:
        logger.debug(
            "[ChannelListener] ignoring post from chat_id=%d (watching %d)",
            message.chat.id,
            _CHANNEL_ID,
        )
        return

    # ── Filter 3: must have a PDF document ────────────────────────────────
    doc = message.document
    if doc is None:
        return
    if not _is_pdf_document(doc):
        logger.debug(
            "[ChannelListener] non-PDF in channel — skipping: mime=%r name=%r",
            doc.mime_type,
            doc.file_name,
        )
        return

    # ── Filter 4: use case wired ──────────────────────────────────────────
    use_case = _get_use_case(message)
    if use_case is None:
        return

    # ── Build input DTO ───────────────────────────────────────────────────
    filename = (doc.file_name or "كتاب-غير-معروف.pdf").strip()
    input_dto = IndexChannelDocumentInput(
        filename=filename,
        file_id=doc.file_id,  # ← only stored reference
        file_unique_id=doc.file_unique_id,  # ← only stored reference
        file_size_bytes=int(doc.file_size or 0),
        fallback_category_id=_DEFAULT_CATEGORY,  # used ONLY if classifier returns None
    )

    logger.info(
        "[ChannelListener] indexing message_id=%d filename=%r size=%d bytes",
        message.message_id,
        filename[:80],
        input_dto.file_size_bytes,
    )

    # ── Execute the use case ──────────────────────────────────────────────
    try:
        result = await use_case(input_dto)
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.error(
            "[ChannelListener] uncaught exception for message_id=%d: %s",
            message.message_id,
            exc,
            exc_info=True,
        )
        return

    if result.is_err():
        err = result.unwrap_err()
        if err == AppError.CONFLICT:
            logger.info(
                "[ChannelListener] message_id=%d duplicate — already indexed",
                message.message_id,
            )
            return
        logger.warning(
            "[ChannelListener] use_case returned Err(%s) for message_id=%d",
            err.name,
            message.message_id,
        )
        return

    out = result.unwrap()
    confidence_label = "confident" if out.category_confident else "fallback"
    logger.info(
        "[ChannelListener] ✓ indexed book_id=%d title=%r category=%s (%s) lang=%s was_new=%s",
        int(out.book_id),
        out.final_title[:60],
        out.auto_category_id,
        confidence_label,
        out.detected_language,
        out.was_new,
    )
