"""presentation/handlers/admin_handler.py.

──────────────────────────────────────────────────────────────────────────────
Admin Dashboard & System Statistics Handler.

STAGE 3 CHANGES
───────────────
* Added two new dashboard buttons:
    👥 إدارة المستخدمين  → shows the user-management command cheatsheet.
    🔁 الطابور والحصّادة  → shows the queue-management command cheatsheet.
* Added two new NavigationCallback destinations (`admin_users_help`,
  `admin_queue_help`) and their handler branches.
* All existing functionality (stats, categories) preserved verbatim.

The actual user-management and queue-management logic lives in:
  presentation/handlers/admin_users_handler.py
  presentation/handlers/admin_queue_handler.py
This file only adds the dashboard discovery affordances.
"""

from __future__ import annotations

import logging
from datetime import UTC
from typing import cast

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramNetworkError
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from application.admin.get_system_stats_use_case import (
    GetSystemStatsUseCase,
    SystemStatsDTO,
)
from application.ports.repositories.admin_repo import AdminRepo
from domain.entities.admin import AdminRole
from infrastructure.bootstrap import DepsBot
from presentation.telegram.handlers.callbacks import CategoryActionCallback, NavigationCallback
from shared.ids import UserId
from shared.result import Err, Ok

logger = logging.getLogger(__name__)

router = Router(name="admin")

# ── Role constants ──────────────────────────────────────────────────────────
_ALLOWED_ROLES = frozenset({AdminRole.SUPER_ADMIN, AdminRole.SUB_ADMIN})

# ── Callback destination tags ───────────────────────────────────────────────
_NAV_ADMIN_STATS = "admin_stats"
_NAV_ADMIN_CATS = "admin_categories"
_NAV_ADMIN_DASHBOARD = "admin_dashboard"
_NAV_ADMIN_USERS_HELP = "admin_users_help"  # ← STAGE 3
_NAV_ADMIN_QUEUE_HELP = "admin_queue_help"  # ← STAGE 3

_ALL_ADMIN_DESTINATIONS = frozenset(
    {
        _NAV_ADMIN_STATS,
        _NAV_ADMIN_CATS,
        _NAV_ADMIN_DASHBOARD,
        _NAV_ADMIN_USERS_HELP,
        _NAV_ADMIN_QUEUE_HELP,
    }
)

# ── Keyboards ───────────────────────────────────────────────────────────────


def _dashboard_keyboard() -> InlineKeyboardMarkup:
    """Build the main admin dashboard keyboard.

    STAGE 3: added user-management and queue-management rows.
    """
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📊 إحصائيات النظام",
                    callback_data=NavigationCallback(destination=_NAV_ADMIN_STATS).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="📁 إدارة الفئات",
                    callback_data=NavigationCallback(destination=_NAV_ADMIN_CATS).pack(),
                ),
            ],
            # ── STAGE 3: new rows ────────────────────────────────────────
            [
                InlineKeyboardButton(
                    text="👥 إدارة المستخدمين",
                    callback_data=NavigationCallback(destination=_NAV_ADMIN_USERS_HELP).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🔁 الطابور والحصّادة",
                    callback_data=NavigationCallback(destination=_NAV_ADMIN_QUEUE_HELP).pack(),
                ),
            ],
        ]
    )


def _back_to_dashboard_keyboard() -> InlineKeyboardMarkup:
    """Keyboard to return to the dashboard from sub-menus."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="◀ لوحة التحكم",
                    callback_data=NavigationCallback(destination=_NAV_ADMIN_DASHBOARD).pack(),
                )
            ]
        ]
    )


# ── Role guard ──────────────────────────────────────────────────────────────


async def _is_admin(telegram_user_id: int, bot: Bot) -> bool:
    """Verify the calling user is an active admin via AdminRepo."""
    try:
        deps_bot = cast(DepsBot, bot)
        admin_repo: AdminRepo = deps_bot.resolve(AdminRepo)  # type: ignore[type-abstract]

        result = await admin_repo.get_by_id(UserId(str(telegram_user_id)))

        if isinstance(result, Ok):
            admin = result.unwrap()
            return admin.is_active and admin.role in _ALLOWED_ROLES

        return False
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.error("Admin role check failed for user_id=%d: %s", telegram_user_id, exc)
        return False


async def _deny(message_or_callback: Message | CallbackQuery) -> None:
    """Send a generic permission-denied response."""
    text = "🚫 ليس لديك صلاحية الوصول إلى هذه الميزة."
    if isinstance(message_or_callback, CallbackQuery):
        await message_or_callback.answer(text, show_alert=True)
    else:
        await message_or_callback.answer(text)


# ── Text formatters ─────────────────────────────────────────────────────────


def _format_stats(stats: SystemStatsDTO) -> str:
    """Format system metrics into a readable HTML message."""
    ts = stats.snapshot_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")

    def _val(v: int | None, label: str) -> str:
        return f"  • {label}: <b>{v if v is not None else '—'}</b>"

    lines = [
        "📊 <b>إحصائيات النظام</b>",
        f"🕐 <i>{ts}</i>",
        "",
        "👤 <u>المستخدمون</u>",
        _val(stats.total_users, "إجمالي المستخدمين"),
        _val(stats.active_user_count, "المستخدمون النشطون"),
        _val(stats.banned_users, "المحظورون"),
        "",
        "📚 <u>المحتوى</u>",
        _val(stats.total_books, "إجمالي الكتب"),
        _val(stats.active_requests, "الطلبات الجارية"),
        _val(stats.pending_requests, "الطلبات المعلّقة"),
        "",
        "🛡 <u>المشرفون</u>",
        _val(stats.total_active_admins, "المشرفون النشطون"),
    ]

    if stats.recent_audit_events:
        lines += ["", "📋 <u>آخر الأحداث</u>"]
        for event in stats.recent_audit_events[:5]:
            timestamp = getattr(event, "timestamp", None) or getattr(event, "occurred_at", None)
            event_ts = timestamp.strftime("%m-%d %H:%M") if timestamp else "??"
            lines.append(f"  [{event_ts}] <code>{event.action}</code>")

    if stats.warnings:
        lines += ["", "⚠️ <i>تحذيرات (بيانات جزئية):</i>"]
        for w in stats.warnings:
            lines.append(f"  – {w}")

    return "\n".join(lines)


def _dashboard_text(admin_name: str) -> str:
    return f"🛠 <b>لوحة تحكم المشرف</b>\n\nمرحباً <b>{admin_name}</b>، اختر إجراءً:"


# ── STAGE 3: help-card texts ────────────────────────────────────────────────

_USERS_HELP_TEXT = """\
👥 <b>إدارة المستخدمين</b>

الأوامر النصية المتاحة:

<b>أي أدمن نشط:</b>
• <code>/banuser ID [سبب]</code>
   حظر مستخدم (مثال: <code>/banuser 12345 إساءة</code>)
• <code>/unbanuser ID</code>
   فك حظر مستخدم

<b>المشرف العام (super_admin) فقط:</b>
• <code>/grantadmin ID</code>
   ترقية مستخدم إلى مشرف فرعي
• <code>/revokeadmin ID</code>
   سحب صلاحية الإدارة

<i>💡 لمعرفة Telegram ID لشخص، اطلب منه إرسال /start لـ @userinfobot.</i>
"""

_QUEUE_HELP_TEXT = """\
🔁 <b>الطابور والحصّادة</b>

الأوامر النصية المتاحة:

• <code>/queue</code>
   عرض آخر 15 عنصر في الطابور مع حالتهم.

• <code>/requeue queue_id_prefix</code>
   إعادة تشغيل عنصر فاشل أو مرفوض (يكفي أول 8 أحرف من الـ id).

• <code>/enqueue_book book_id</code>
   إضافة كتاب موجود في جدول books للطابور يدوياً.

<b>الرموز:</b>
🟡 pending · 📥 queued · ⚙️ processing
✅ fulfilled · ⚠️ failed · 🛑 rejected
"""

# ── /admin command ──────────────────────────────────────────────────────────


@router.message(Command("admin"))
async def cmd_admin(message: Message) -> None:
    """Entry point for the admin dashboard command."""
    user = message.from_user
    if user is None:
        return

    if not await _is_admin(user.id, message.bot):  # type: ignore[arg-type]
        await _deny(message)
        return

    logger.info("Admin dashboard opened by user_id=%d (@%s)", user.id, user.username)

    display_name = user.full_name or user.username or str(user.id)
    await message.answer(
        _dashboard_text(display_name),
        parse_mode="HTML",
        reply_markup=_dashboard_keyboard(),
    )


# ── NavigationCallback dispatcher ───────────────────────────────────────────


@router.callback_query(NavigationCallback.filter(F.destination.in_(_ALL_ADMIN_DESTINATIONS)))
async def handle_admin_navigation(
    callback: CallbackQuery,
    callback_data: NavigationCallback,
) -> None:
    """Route admin navigation callbacks to appropriate sub-handlers."""
    destination = callback_data.destination
    user = callback.from_user

    if user is None or not await _is_admin(user.id, callback.bot):  # type: ignore[arg-type]
        await _deny(callback)
        return

    await callback.answer()

    if destination == _NAV_ADMIN_STATS:
        await _handle_stats(callback)
    elif destination == _NAV_ADMIN_CATS:
        await _handle_manage_categories(callback)
    elif destination == _NAV_ADMIN_DASHBOARD:
        await _handle_back_to_dashboard(callback)
    elif destination == _NAV_ADMIN_USERS_HELP:
        await _handle_users_help(callback)
    elif destination == _NAV_ADMIN_QUEUE_HELP:
        await _handle_queue_help(callback)


# ── Sub-handlers ────────────────────────────────────────────────────────────


async def _handle_stats(callback: CallbackQuery) -> None:
    if not isinstance(callback.message, Message):
        return

    deps_bot = cast(DepsBot, callback.bot)
    use_case: GetSystemStatsUseCase = deps_bot.resolve(GetSystemStatsUseCase)

    result = await use_case()

    if isinstance(result, Err):
        logger.error("GetSystemStatsUseCase failed: %s", result.error)
        await callback.message.edit_text(
            "⚠️ تعذّر جلب إحصائيات النظام. يرجى المحاولة لاحقاً.",
            reply_markup=_back_to_dashboard_keyboard(),
        )
        return

    if isinstance(result, Ok):
        stats = result.unwrap()
        await callback.message.edit_text(
            _format_stats(stats),
            parse_mode="HTML",
            reply_markup=_back_to_dashboard_keyboard(),
        )


async def _handle_manage_categories(callback: CallbackQuery) -> None:
    """Switch view to category management root."""
    if not isinstance(callback.message, Message):
        return

    root_browse_keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📂 عرض الفئات الرئيسية",
                    callback_data=CategoryActionCallback(action="browse", cat_id=0).pack(),
                )
            ],
            [
                InlineKeyboardButton(
                    text="◀ لوحة التحكم",
                    callback_data=NavigationCallback(destination=_NAV_ADMIN_DASHBOARD).pack(),
                )
            ],
        ]
    )

    await callback.message.edit_text(
        "📁 <b>إدارة الفئات</b>\n\nاضغط على الزر أدناه لتصفّح شجرة الفئات أو إدارتها:",
        parse_mode="HTML",
        reply_markup=root_browse_keyboard,
    )


async def _handle_back_to_dashboard(callback: CallbackQuery) -> None:
    """Return the user to the main dashboard menu."""
    if not isinstance(callback.message, Message):
        return

    user = callback.from_user
    display_name = user.full_name or user.username or str(user.id) if user else "Admin"

    await callback.message.edit_text(
        _dashboard_text(display_name),
        parse_mode="HTML",
        reply_markup=_dashboard_keyboard(),
    )


# ── STAGE 3: help-card sub-handlers ─────────────────────────────────────────


async def _handle_users_help(callback: CallbackQuery) -> None:
    """Display the user-management commands cheatsheet."""
    if not isinstance(callback.message, Message):
        return
    await callback.message.edit_text(
        _USERS_HELP_TEXT,
        parse_mode="HTML",
        reply_markup=_back_to_dashboard_keyboard(),
    )


async def _handle_queue_help(callback: CallbackQuery) -> None:
    """Display the queue-management commands cheatsheet."""
    if not isinstance(callback.message, Message):
        return
    await callback.message.edit_text(
        _QUEUE_HELP_TEXT,
        parse_mode="HTML",
        reply_markup=_back_to_dashboard_keyboard(),
    )
