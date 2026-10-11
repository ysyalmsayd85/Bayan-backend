"""presentation/telegram/handlers/help_handler.py.

──────────────────────────────────────────────────────────────────────────────
Handler: /help command — دليل مكتبة زمزم 💡.

Responsibilities (thin, read-only handler — zero side effects)
──────────────────────────────────────────────────────────────
Render a beautifully formatted, multi-section Arabic help message that
explains every feature of Zamzam library in her own warm Khaleeji voice.

No repositories are called — help is purely presentational.

Message design principles
──────────────────────────
• Sections separated by visual dividers for scannability on mobile.
• Every section leads with an emoji and a bold Arabic title.
• Language: محكية خليجية خفيفة — conversational, not bureaucratic.
• Inline keyboard at the bottom so the user can act immediately after reading.
• Parse mode: HTML (simpler than MarkdownV2 for multi-line structured text).

Aiogram v3
──────────
• Registered on ``Command("help")`` and on the ``action:help`` callback
  (fired from the /start inline keyboard's "مساعدة 💡" button).
"""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramNetworkError
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from presentation.telegram.handlers.callbacks import NavigationCallback

logger = logging.getLogger(__name__)

# ── Module-level Router ────────────────────────────────────────────────────────
router: Router = Router(name="help")

# ── Help message ───────────────────────────────────────────────────────────────
_HELP_MESSAGE = """\
<b>📚 دليل مكتبة زمزم — كل اللي تحتاج تعرفه</b>
━━━━━━━━━━━━━━━━━━━━━━━━━━━

🔍 <b>البحث عن كتاب</b>
أرسل اسم الكتاب أو المؤلف مباشرةً، وأنا أدور لك.
مثال: <code>أرسطو وفن الشعر</code> أو <code>نجيب محفوظ</code>
• تقدر تكتب بالعربي أو الإنجليزي
• لو ما لقيت بالاسم، جرّب كلمة من الموضوع
• ابدأ رسالتك بـ <b>/search</b> للبحث المباشر

━━━━━━━━━━━━━━━━━━━━━━━━━━━

📬 <b>طلب كتاب مو موجود</b>
لو دورت ما لقيت — ما تشيل هم!
اضغط <b>طلب كتاب جديد 📬</b> أو أرسل:
<code>/request اسم الكتاب — المؤلف</code>
وأنا أضيفه لقائمة الاقتناء بأسرع وقت 🕐

━━━━━━━━━━━━━━━━━━━━━━━━━━━

💬 <b>الدردشة مع زمزم</b>
مو لازم تبحث — تقدر تكلمني بشكل طبيعي:
• <i>"وش تنصح فيه لو أنا أحب روايات الخيال العلمي؟"</i>
• <i>"اشرح لي فرق بين الذكاء الاصطناعي والتعلم الآلي"</i>
• <i>"مو عارف وش أقرأ الأسبوع هذا"</i>
أنا هنا للنقاش والتوصية بنفس القدر 😊

━━━━━━━━━━━━━━━━━━━━━━━━━━━

📂 <b>الأقسام والتصنيفات</b>
المكتبة مقسّمة لأقسام متخصصة:
رواية • علوم • تاريخ • فلسفة • تقنية • قانون وأكثر
اضغط <b>قائمة الأقسام 📂</b> لتتصفّح بالتصنيف

━━━━━━━━━━━━━━━━━━━━━━━━━━━

📥 <b>تحميل الكتب</b>
بعد ما تلقى كتابك، اضغط <b>تحميل 📥</b>
الملف يوصلك مباشرة على تيليغرام — ما في روابط خارجية

━━━━━━━━━━━━━━━━━━━━━━━━━━━

⚙️ <b>أوامر سريعة</b>
/start — الصفحة الرئيسية
/search — ابحث عن كتاب
/request — اطلب كتاب جديد
/help — هالرسالة اللي تقرأها الحين 😄

━━━━━━━━━━━━━━━━━━━━━━━━━━━

<i>💛 زمزم موجودة على مدار الساعة — ما في سؤال صغير ولا كبير!</i>\
"""

# ── Back-to-start keyboard ─────────────────────────────────────────────────────


def _build_help_keyboard() -> InlineKeyboardMarkup:
    """Offer immediate next actions after reading the help guide."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="ابحث عن كتاب 🔍",
                    callback_data=NavigationCallback(destination="search").pack(),
                ),
                InlineKeyboardButton(
                    text="تحدث مع زمزم 💬",
                    callback_data=NavigationCallback(destination="chat").pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🏠 القائمة الرئيسية",
                    callback_data=NavigationCallback(destination="main_menu").pack(),
                ),
            ],
        ]
    )


# ── Handlers ───────────────────────────────────────────────────────────────────


@router.message(Command("help"))
async def handle_help_command(message: Message) -> None:
    """Respond to the /help slash command."""
    await _send_help(message)


@router.callback_query(NavigationCallback.filter(F.destination == "help"))
async def handle_help_callback(callback: CallbackQuery) -> None:
    """Respond to the 'مساعدة 💡' inline button pressed from the /start menu.

    PHASE 18 FIX: Guard against InaccessibleMessage before calling edit_text.
    """
    # Always acknowledge the callback to remove the loading spinner
    await callback.answer()

    if callback.message is None:
        return

    # CRITICAL FIX: Check if the message is editable (not InaccessibleMessage)
    if not isinstance(callback.message, Message):
        # If message is inaccessible (e.g., deleted), send a new message instead
        try:
            await callback.message.answer(
                text=_HELP_MESSAGE,
                parse_mode="HTML",
                reply_markup=_build_help_keyboard(),
            )
        except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
            logger.error("[HelpHandler] Failed to send help message: %s", exc)
        return

    try:
        await callback.message.edit_text(
            text=_HELP_MESSAGE,
            parse_mode="HTML",
            reply_markup=_build_help_keyboard(),
        )
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError):
        # edit_text fails if the message content hasn't changed or was deleted;
        # send a fresh message instead.
        try:
            await callback.message.answer(
                text=_HELP_MESSAGE,
                parse_mode="HTML",
                reply_markup=_build_help_keyboard(),
            )
        except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
            logger.error("[HelpHandler] Failed to send help message: %s", exc)


# ── Internal helper ────────────────────────────────────────────────────────────


async def _send_help(message: Message) -> None:
    """Shared logic for sending the help message."""
    try:
        await message.answer(
            text=_HELP_MESSAGE,
            parse_mode="HTML",
            reply_markup=_build_help_keyboard(),
        )
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.error(
            "[HelpHandler] Failed to send help to user_id=%s: %s",
            message.from_user.id if message.from_user else "unknown",
            exc,
        )
        # Plain-text fallback — never leave the user with silence
        try:
            await message.answer("💡 للمساعدة أرسل اسم الكتاب أو المؤلف مباشرةً، أو اضغط /start للقائمة الرئيسية.")
        except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
            logger.warning("[HelpHandler] reply failed: %s", exc)
