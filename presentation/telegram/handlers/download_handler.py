"""presentation/handlers/download_handler.py.

معالج التحميل لبوت زمزم.

BAYAN MIGRATION (Centralized Core — Step 7)
───────────────────────────────────────────
Telegram is now a pure presentation interface:

• Delivery uses the universal ``book.file_url`` (Cloudflare R2 HTTPS URL).
  aiogram's ``send_document`` accepts an HTTPS URL directly, so the same
  handle Web/Mobile use is what Telegram sends.  Legacy ``file_id`` is kept
  only as a transitional fallback for rows not yet backfilled to R2.
• The "cached" fast-path triggers when EITHER ``file_url`` or the legacy
  ``file_id`` is present.

FIX ② (Phase 1) — harvest path no longer runs synchronously
────────────────────────────────────────────────────────────
When a catalogued book has no file yet, ``_enqueue_harvest`` now routes through
``RequestBookUseCase`` (the same path the "طلب الكتاب" button uses) instead of
calling ``HarvestBookUseCase.execute`` inline. This creates the ``book_request``
row that the notification fan-out needs, enqueues a QUEUED ``DailyQueueItem`` for
the standalone harvest worker, and returns immediately — no blocking of the bot
callback. Actual delivery happens later via the outbox + delivery consumer.
"""

from __future__ import annotations

import logging
from typing import cast

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramNetworkError
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from application.ports.repositories.book_repo import BookRepo
from application.use_cases.request_book_use_case import RequestBookInput, RequestBookUseCase
from domain.entities.book import Book
from domain.entities.daily_queue_item import QueueSource
from infrastructure.bootstrap import DepsBot
from presentation.telegram.handlers.callbacks import BookActionCallback
from shared.ids import BookId, UserId
from shared.result import Err, Ok

logger = logging.getLogger(__name__)

router = Router(name="download")
_DOWNLOAD_FILTER = BookActionCallback.filter(F.action == "download")


def _retry_keyboard(book_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔄 تحديث / إعادة المحاولة",
                    callback_data=BookActionCallback(action="download", book_id=book_id).pack(),
                )
            ]
        ]
    )


def _get_deps(bot: Bot) -> DepsBot:
    return cast(DepsBot, bot)


def _download_handle(book: Book) -> str | None:
    """Return the best available download handle: universal URL, else legacy id."""
    return getattr(book, "file_url", None) or getattr(book, "file_id", None)


async def _fetch_book(deps: DepsBot, book_id: int, message: Message, callback: CallbackQuery) -> Book | None:
    book_repo = deps.resolve(BookRepo)  # type: ignore[type-abstract]
    book_result = await book_repo.get_by_id(BookId(book_id))

    if isinstance(book_result, Err):
        logger.warning(
            "Download requested for unknown book_id=%d by user=%s: %s",
            book_id,
            callback.from_user.id if callback.from_user else "?",
            book_result.unwrap_err(),
        )
        await message.answer("⚠️ لم يُعثر على الكتاب المطلوب. ربما تمّ حذفه.")
        return None
    return book_result.unwrap() if isinstance(book_result, Ok) else None


async def _send_cached_document(bot: Bot, book: Book, book_id: int, message: Message, callback: CallbackQuery) -> None:
    # BAYAN MIGRATION: prefer the universal R2 URL; fall back to legacy file_id.
    handle = _download_handle(book)
    logger.info(
        "Serving download handle for book_id=%d to user=%s (via_url=%s)",
        book_id,
        callback.from_user.id if callback.from_user else "?",
        bool(getattr(book, "file_url", None)),
    )
    if handle is None:
        logger.warning("Download handle is None for book_id=%d — no file_url or file_id.", book_id)
        await message.answer("⚠️ لا يوجد ملف للتحميل لهذا الكتاب بعد.")
        return
    caption = f"📖 <b>{book.title}</b>\n✍️ {book.author}\n\nحمّل الكتاب وتمتّع بالقراءة! 🌟"
    try:
        await bot.send_document(
            chat_id=message.chat.id,
            document=handle,
            caption=caption,
            parse_mode="HTML",
        )
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.error("Failed to send document for book_id=%d: %s", book_id, exc)
        await message.answer(
            "⚠️ حدث خطأ أثناء إرسال الملف. يرجى المحاولة لاحقاً.",
            reply_markup=_retry_keyboard(book_id),
        )


async def _enqueue_harvest(deps: DepsBot, book: Book, book_id: int, message: Message, callback: CallbackQuery) -> None:
    """تسجيل طلب الكتاب وإضافته لطابور الحصاد (غير متزامن).

    FIX ② — لماذا تغيّر هذا المعالج
    ────────────────────────────────
    الإصدار السابق كان يستدعي ``HarvestBookUseCase.execute`` **بشكل متزامن**
    داخل callback تيليغرام مع ``DailyQueueItem`` لم يُضَف للطابور أصلاً، وثلاث
    نتائج خاطئة:
      • الحصاد الكامل (بحث + تنزيل + رفع R2) يُنفَّذ داخل الـ callback فيحجب
        البوت ويتجاوز مهلة الـ callback.
      • صف الطابور غير محفوظ، فدوال increment_retries / mark_status تعمل على
        صف غير موجود.
      • لا يُنشأ صف ``book_request``، فيفشل فان-آوت الإشعار لاحقاً في إيجاد أي
        طلب معلّق — أي أن المستخدم الطالب لا يصله الكتاب حتى لو نجح الحصاد.

    الإصدار الجديد يمرّ عبر ``RequestBookUseCase`` (نفس مسار زر «طلب الكتاب»)
    الذي ينشئ ``book_request`` بحالة PENDING ويضيف ``DailyQueueItem`` بحالة
    QUEUED ليلتقطه عامل الحصاد المستقل. التسليم الفعلي يتم لاحقاً عبر
    ``notification_outbox`` + الـ consumer دون أي حجب للبوت.
    """
    user = callback.from_user
    if user is None:
        await message.answer("⚠️ تعذّر تحديد هويتك. جرّب من جديد.")
        return

    logger.info(
        "Book book_id=%d has no file; submitting harvest request for user=%s.",
        book_id,
        user.id,
    )

    request_uc: RequestBookUseCase = deps.resolve(RequestBookUseCase)
    result = await request_uc(
        RequestBookInput(
            user_id=UserId(str(user.id)),
            book_id=BookId(book_id),
            title=book.title,
            author=book.author,
            source=QueueSource.TELEGRAM_REQUEST,
            user_is_banned=False,
        )
    )

    if isinstance(result, Err):
        logger.error("Harvest request failed for book_id=%d: %s", book_id, result.unwrap_err())
        await message.answer(
            "⚠️ تعذّر بدء تنزيل الكتاب في هذه اللحظة.\nيرجى المحاولة لاحقاً.",
            reply_markup=_retry_keyboard(book_id),
        )
        return

    output = result.unwrap()
    if output.is_new:
        body = (
            f"⏳ <b>جارٍ تجهيز الكتاب…</b>\n\n"
            f"📖 <b>{book.title}</b> — {book.author}\n\n"
            "بيوصلك الملف تلقائياً فور جهوزه 🔔 قد يستغرق ذلك بضع دقائق."
        )
    else:
        body = (
            f"📌 <b>طلبك مسجّل أصلاً</b>\n\n📖 <b>{book.title}</b> — {book.author}\n\nما تقلق — بيوصلك الملف فور جهوزه 🔔"
        )

    await message.answer(body, parse_mode="HTML", reply_markup=_retry_keyboard(book_id))


async def _process_download(callback: CallbackQuery, book_id: int, bot: Bot) -> None:
    if not isinstance(callback.message, Message):
        logger.warning("callback.message is not a Message (%r)", type(callback.message))
        return

    message: Message = callback.message

    deps = _get_deps(bot)
    book = await _fetch_book(deps, book_id, message, callback)
    if book is None:
        return

    # BAYAN MIGRATION: cached fast-path when EITHER a universal URL or a
    # legacy Telegram file_id is present.
    if _download_handle(book):
        await _send_cached_document(bot, book, book_id, message, callback)
    else:
        await _enqueue_harvest(deps, book, book_id, message, callback)


@router.callback_query(_DOWNLOAD_FILTER)
async def handle_book_download(callback: CallbackQuery, callback_data: BookActionCallback) -> None:
    """Handle a download button press for a book."""
    await callback.answer()

    # FIX: callback.bot is typed as Bot | None by aiogram — guard before passing
    # to _process_download which requires a concrete Bot instance.
    if callback.bot is None:
        logger.error(
            "handle_book_download: callback.bot is None for book_id=%d — cannot process.",
            callback_data.book_id,
        )
        return

    await _process_download(callback, callback_data.book_id, callback.bot)
