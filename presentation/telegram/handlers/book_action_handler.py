"""presentation/handlers/book_action_handler.py.

──────────────────────────────────────────────────────────────────────────────
Handler: Inline button actions on book result cards.
Supports full card views & direct document deliveries.

BAYAN MIGRATION (Centralized Core — Step 7)
───────────────────────────────────────────
Telegram is a pure presentation interface.  ``_handle_view`` now delivers the
document using the universal ``book.file_url`` (Cloudflare R2 HTTPS URL) — the
same handle Web/Mobile use — with the legacy Telegram ``file_id`` kept only as
a transitional fallback.  aiogram's ``answer_document`` accepts an HTTPS URL
directly.  No other logic changed.
"""

from __future__ import annotations

import hashlib as _hashlib
import logging
from typing import cast

from aiogram import Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramNetworkError
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from application.use_cases.request_book_use_case import (
    RequestBookInput,
    RequestBookOutput,
    RequestBookUseCase,
)
from infrastructure.bootstrap import DepsBot
from presentation.telegram.handlers.callbacks import BookActionCallback, RequestBookCallback
from shared.errors import AppError
from shared.ids import BookId, UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)

# ── Module-level Router ────────────────────────────────────────────────────────
router: Router = Router(name="book_action")

# ── Zamzam persona strings ─────────────────────────────────────────────────────
_MSG_REQUEST_SUCCESS_NEW = "✅ <b>تم تسجيل طلبك!</b>\nزمزم راحت تدور على الكتاب هذا وتوصّله لك بأسرع وقت 📬"
_MSG_REQUEST_SUCCESS_EXISTING = (
    "📌 <b>طلبك موجود أصلاً في القائمة</b>\nما تقلق، زمزم ما نسته — لما يوصل تعرف أول واحد 🔔"
)
_MSG_REQUEST_FORBIDDEN = "⛔ <b>ما أقدر أكمل طلبك</b>\nحسابك موقوف مؤقتاً. تواصل مع الدعم إذا تعتقد أن في خطأ."
_MSG_REQUEST_ERROR = "⚠️ صار خطأ وأنا أسجّل طلبك — جرّب مرة ثانية بعد شوي 🙏"
_MSG_DETAILS_UNAVAILABLE = "ℹ️ ما في تفاصيل إضافية متاحة لهذا الكتاب الحين."

# Phase 1: harvest request strings
_MSG_HARVEST_SUCCESS = "✅ <b>تم تسجيل طلبك!</b>\nالحصادة ستبحث عن الكتاب في المصادر الخارجية وتوصّله لك بأسرع وقت 📬"
_MSG_HARVEST_EXISTING = "📌 <b>طلبك موجود أصلاً في القائمة</b>\nالحصادة ما نسته — لما يوصل تعرف أول واحد 🔔"
_MSG_HARVEST_ERROR = "⚠️ صار خطأ وأنا أسجّل طلب الحصادة — جرّب مرة ثانية بعد شوي 🙏"
_TOAST_HARVEST_SUCCESS = "تم تسجيل طلبك! الحصادة تبحث الآن... 📚"
_TOAST_HARVEST_EXISTING = "📌 طلبك موجود أصلاً، ما تقلق!"
_TOAST_HARVEST_ERROR = "⚠️ صار خطأ — جرّب بعد شوي"


# ── Keyboard builders ──────────────────────────────────────────────────────────


def _build_book_card_keyboard(
    book_id: int,
    *,
    already_requested: bool = False,
    has_file: bool = False,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    if has_file:
        rows.append(
            [
                InlineKeyboardButton(
                    text="تحميل 📥",
                    callback_data=BookActionCallback(action="download", book_id=book_id).pack(),
                ),
                InlineKeyboardButton(
                    text="تفاصيل ℹ️",
                    callback_data=BookActionCallback(action="details", book_id=book_id).pack(),
                ),
            ]
        )
    else:
        request_btn = InlineKeyboardButton(
            text="✅ تم الطلب" if already_requested else "طلب الكتاب 📬",
            callback_data=BookActionCallback(action="request", book_id=book_id).pack(),
        )
        rows.append([request_btn])
        rows.append(
            [
                InlineKeyboardButton(
                    text="تفاصيل ℹ️",
                    callback_data=BookActionCallback(action="details", book_id=book_id).pack(),
                ),
                InlineKeyboardButton(
                    text="كتب مشابهة 🔍",
                    callback_data=BookActionCallback(action="similar", book_id=book_id).pack(),
                ),
            ]
        )

    return InlineKeyboardMarkup(inline_keyboard=rows)


def _build_requested_keyboard(book_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ تم الطلب",
                    callback_data=BookActionCallback(action="request", book_id=book_id).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="تفاصيل ℹ️",
                    callback_data=BookActionCallback(action="details", book_id=book_id).pack(),
                ),
                InlineKeyboardButton(
                    text="كتب مشابهة 🔍",
                    callback_data=BookActionCallback(action="similar", book_id=book_id).pack(),
                ),
            ],
        ]
    )


# ── Dependency helpers ─────────────────────────────────────────────────────────


def _get_request_uc(callback: CallbackQuery) -> RequestBookUseCase | None:
    """C-3 Fix: Retrieve RequestBookUseCase via typed DepsBot cast."""
    if callback.bot is None:
        return None
    deps_bot = cast(DepsBot, callback.bot)
    return deps_bot.resolve(RequestBookUseCase)


# ── Harvest use-case logic ─────────────────────────────────────────────────────


def _derive_synthetic_book_id(query: str) -> BookId:
    """BookId derivation.

    ─────────────────
    The harvest button is created from a free-text query, not an existing
    ``Book.id``. We synthesise a deterministic integer from the first 8 hex
    digits of MD5(query) so that:
    • The same query from the same user is idempotent (duplicate guard fires).
    • The integer fits in a Postgres ``BIGINT`` column.
    """
    query_hash_int = int(_hashlib.md5(query.encode(), usedforsecurity=False).hexdigest()[:8], 16)
    return BookId(query_hash_int)


async def _execute_request_use_case(
    request_uc: RequestBookUseCase,
    user_id: UserId,
    book_id: BookId,
    book_title: str = "",
) -> Result[RequestBookOutput, AppError]:
    """Run RequestBookUseCase and return the raw Result."""
    return await request_uc(
        RequestBookInput(
            user_id=user_id,
            book_id=book_id,
            title=book_title,
            user_is_banned=False,
        )
    )


# ── Telegram UI helpers for harvest ───────────────────────────────────────────


async def _send_harvest_follow_up(callback: CallbackQuery, follow_up: str) -> None:
    """Send the follow-up confirmation message after a harvest request."""
    try:
        if isinstance(callback.message, Message):
            await callback.message.answer(follow_up, parse_mode="HTML")
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.warning("[BookActionHandler] harvest follow-up message failed: %s", exc)


async def _remove_harvest_button(callback: CallbackQuery) -> None:
    """Remove the harvest button so the user cannot re-tap endlessly."""
    try:
        if isinstance(callback.message, Message):
            await callback.message.edit_reply_markup(reply_markup=None)
    except TelegramBadRequest as exc:
        if "not modified" not in str(exc).lower():
            logger.warning("[BookActionHandler] edit_reply_markup (harvest) failed: %s", exc)


# ══════════════════════════════════════════════════════════════════════════════
# Phase 1: Harvest / Queue request handler
# ══════════════════════════════════════════════════════════════════════════════


@router.callback_query(RequestBookCallback.filter())
async def handle_harvest_request(
    callback: CallbackQuery,
    callback_data: RequestBookCallback,
) -> None:
    """Handle taps on "📬 إرسال الحصادة للبحث"."""
    if callback.from_user is None:
        await callback.answer()
        return

    query = callback_data.query
    user_id = UserId(str(callback.from_user.id))

    logger.info(
        "[BookActionHandler] harvest request — user_id=%s query=%r",
        callback.from_user.id,
        query,
    )

    request_uc = _get_request_uc(callback)
    if request_uc is None:
        logger.error("[BookActionHandler] request_book_uc not found in bot data")
        await callback.answer(_TOAST_HARVEST_ERROR, show_alert=True)
        return

    synthetic_book_id = _derive_synthetic_book_id(query)

    result = await _execute_request_use_case(request_uc, user_id, synthetic_book_id, book_title=query)

    if isinstance(result, Err):
        err = result.error
        logger.warning(
            "[BookActionHandler] harvest request failed user_id=%s query=%r: %s",
            callback.from_user.id,
            query,
            err,
        )
        await callback.answer(_TOAST_HARVEST_ERROR, show_alert=True)
        return

    if isinstance(result, Ok):
        output = result.unwrap()
        is_new = output.is_new

        toast = _TOAST_HARVEST_SUCCESS if is_new else _TOAST_HARVEST_EXISTING
        follow_up = _MSG_HARVEST_SUCCESS if is_new else _MSG_HARVEST_EXISTING

        await callback.answer(toast, show_alert=False)
        await _send_harvest_follow_up(callback, follow_up)
        await _remove_harvest_button(callback)


# ══════════════════════════════════════════════════════════════════════════════
# Book card action handler
# ══════════════════════════════════════════════════════════════════════════════


@router.callback_query(BookActionCallback.filter())
async def handle_book_action(
    callback: CallbackQuery,
    callback_data: BookActionCallback,
) -> None:
    """Dispatch all inline button presses on book cards to the correct action."""
    if callback.from_user is None:
        await callback.answer()
        return

    action = callback_data.action
    book_id = callback_data.book_id

    logger.info(
        "[BookActionHandler] user_id=%s action=%r book_id=%d",
        callback.from_user.id,
        action,
        book_id,
    )

    if action == "request":
        await _handle_request(callback, book_id)
    elif action == "details":
        await _handle_details(callback, book_id)
    elif action == "similar":
        await _handle_similar(callback, book_id)
    elif action == "view":  # ✅ تم ربط دالة استعراض الكتب وتوفيرها فورياً هنا
        await _handle_view(callback, book_id)
    else:
        logger.warning("[BookActionHandler] unknown action=%r — ignoring", action)
        await callback.answer("⚠️ هذا الزر ما يعمل الحين", show_alert=False)


# ── Action implementations ─────────────────────────────────────────────────────


async def _handle_request(callback: CallbackQuery, book_id: int) -> None:
    """Submit a request for an already-catalogued book."""
    user_id = UserId(str(callback.from_user.id))

    request_uc = _get_request_uc(callback)
    if request_uc is None:
        logger.error("[BookActionHandler] request_book_uc not found in bot data")
        await callback.answer("⚠️ في خطأ داخلي — جرّب لاحقاً", show_alert=True)
        return

    result = await _execute_request_use_case(request_uc, user_id, BookId(book_id))

    if isinstance(result, Err):
        err = result.error
        logger.warning(
            "[BookActionHandler] request failed user_id=%s book_id=%d: %s",
            callback.from_user.id,
            book_id,
            err,
        )
        if err is AppError.FORBIDDEN:
            await callback.answer(_MSG_REQUEST_FORBIDDEN, show_alert=True)
        else:
            await callback.answer(_MSG_REQUEST_ERROR, show_alert=True)
        return

    if isinstance(result, Ok):
        output = result.unwrap()
        is_new = output.is_new

        await _update_request_keyboard(callback, book_id)

        toast = "📌 طلبك موجود أصلاً، ما تقلق!" if not is_new else "✅ تم تسجيل طلبك!"
        await callback.answer(toast, show_alert=False)

        confirmation = _MSG_REQUEST_SUCCESS_EXISTING if not is_new else _MSG_REQUEST_SUCCESS_NEW
        await _send_request_confirmation(callback, confirmation)


async def _update_request_keyboard(callback: CallbackQuery, book_id: int) -> None:
    """Edit the book card keyboard in-place to reflect the 'requested' state."""
    new_keyboard = _build_requested_keyboard(book_id)
    try:
        if isinstance(callback.message, Message):
            await callback.message.edit_reply_markup(reply_markup=new_keyboard)
    except TelegramBadRequest as exc:
        if "not modified" not in str(exc).lower():
            logger.warning("[BookActionHandler] edit_reply_markup failed: %s", exc)


async def _send_request_confirmation(callback: CallbackQuery, text: str) -> None:
    """Send the post-request confirmation follow-up message."""
    try:
        if isinstance(callback.message, Message):
            await callback.message.answer(text, parse_mode="HTML")
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.warning("[BookActionHandler] follow-up message failed: %s", exc)


async def _handle_details(callback: CallbackQuery, book_id: int) -> None:
    await callback.answer("ℹ️ التفاصيل الإضافية قريباً!", show_alert=False)
    try:
        if isinstance(callback.message, Message):
            await callback.message.answer(_MSG_DETAILS_UNAVAILABLE, parse_mode="HTML")
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.warning("[BookActionHandler] details notice failed: %s", exc)


async def _handle_similar(callback: CallbackQuery, book_id: int) -> None:
    await callback.answer("🔍 البحث عن كتب مشابهة قريباً!", show_alert=False)


# ── ✅ معالج استعراض وإرسال ملف الكتاب المباشر (New View Action) ─────────────────
async def _handle_view(callback: CallbackQuery, book_id: int) -> None:
    """Fetch the book details and send the actual document with its rich caption."""
    if callback.bot is None:
        await callback.answer("⚠️ عذراً، البوت غير متاح حالياً.")
        return

    deps_bot = cast(DepsBot, callback.bot)
    from application.ports.repositories.book_repo import BookRepo

    try:
        book_repo = deps_bot.resolve(BookRepo)  # type: ignore[type-abstract]
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as e:
        logger.error("[BookActionHandler] Failed to get BookRepo from DI: %s", e)
        await callback.answer("⚠️ خطأ في الاتصال بقاعدة البيانات.", show_alert=True)
        return

    res = await book_repo.get_by_id(BookId(book_id))
    if isinstance(res, Err):
        await callback.answer("⚠️ لم يتم العثور على هذا الكتاب في المكتبة.", show_alert=True)
        return

    book = res.unwrap()

    # تعديل وتنسيق الحجم بالشكل الصحيح
    size_text = f"{book.file_size_mb:.2f} MB" if book.file_size_mb else "غير معروف"
    year_line = f"\n📅 <b>سنة الإصدار:</b> {book.pub_year}" if book.pub_year else ""

    caption = (
        f"📘 <b>الكتاب:</b> {book.title}\n"
        f"✍️ <b>المؤلف:</b> {book.author}\n"
        f"📖 <b>نبذة مختصرة:</b> {book.description or 'لا توجد نبذة حالياً.'}\n"
        f"🗂️ <b>القسم:</b> {book.tags or '#كتب'}{year_line}\n"
        f"📏 <b>حجم الملف:</b> [{size_text}]\n\n"
        f"📥 <b>اضغط على الملف أدناه للتحميل 👇</b>"
    )

    details_kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="📖 معلومات الكتاب", callback_data=f"book_{book.id}")]]
    )

    # BAYAN MIGRATION: prefer the universal R2 URL; fall back to legacy file_id.
    file_handle = getattr(book, "file_url", None) or getattr(book, "file_id", None)

    try:
        if isinstance(callback.message, Message):
            # إرسال الملف مباشرة إذا كان متوفراً (رابط R2 الموحّد أو file_id القديم)
            if file_handle:
                await callback.message.answer_document(
                    document=file_handle, caption=caption, parse_mode="HTML", reply_markup=details_kb
                )
            else:
                # العودة لعرض الكارت العادي إن لم يتوفر الملف الفعلي
                fallback_text = (
                    f"📘 <b>{book.title}</b>\n\n"
                    f"✍️ <b>المؤلف:</b> {book.author}\n"
                    f"📅 <b>سنة الإصدار:</b> {book.pub_year or 'غير معروف'}\n"
                    f"📏 <b>الحجم:</b> {size_text}\n\n"
                    f"📖 <b>الوصف:</b>\n{book.description or 'لا يوجد وصف حالياً.'}"
                )
                await callback.message.answer(fallback_text, parse_mode="HTML", reply_markup=details_kb)
        await callback.answer()
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.error("[BookActionHandler] Failed to deliver book_id=%d: %s", book_id, exc)
        await callback.answer("⚠️ حدث خطأ فني أثناء تسليم ملف الكتاب.", show_alert=True)


# ── Public helper: build a fresh book card keyboard (used by chat_handler) ────


def build_book_card_keyboard(
    book_id: int,
    *,
    already_requested: bool = False,
    has_file: bool = False,
) -> InlineKeyboardMarkup:
    """Public facade imported by ``chat_handler`` to attach keyboards to result cards."""
    return _build_book_card_keyboard(
        book_id,
        already_requested=already_requested,
        has_file=has_file,
    )
