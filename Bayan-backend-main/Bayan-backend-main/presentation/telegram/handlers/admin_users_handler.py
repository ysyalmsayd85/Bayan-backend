"""presentation/handlers/admin_users_handler.py.

──────────────────────────────────────────────────────────────────────────────
Admin command handlers for user management.

COMMANDS
────────
/banuser <user_id> [reason]   — Ban a user.  Any active admin may use.
/unbanuser <user_id>          — Lift a ban.  Any active admin may use.
/grantadmin <user_id>         — Promote to sub_admin.  SUPER_ADMIN only.
/revokeadmin <user_id>        — Demote an admin.       SUPER_ADMIN only.

DESIGN
──────
* All role / permission enforcement lives inside `ManageUsersUseCase`.
  This handler is intentionally thin: it parses input, calls the
  use-case, and renders the outcome.  No business logic here.
* Errors are mapped to Arabic user-facing messages via `_err_message`.
* Audit IDs returned by every successful call are surfaced to the
  admin so they can trace the action in `admin_audit_log`.
"""

from __future__ import annotations

import logging

from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from application.admin.manage_users_use_case import ManageUsersUseCase
from domain.entities.admin import AdminRole
from infrastructure.bootstrap import DepsBot
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err

logger = logging.getLogger(__name__)

router: Router = Router(name="admin_users")


# ── Helpers ──────────────────────────────────────────────────────────────────


def _parse_user_id(text: str | None) -> int | None:
    """Extract the first whitespace-separated token as a positive int.

    Returns None on any parse failure.  This is intentionally lenient —
    /banuser 12345 some reason here   → returns 12345.
    """
    if not text:
        return None
    first = text.strip().split(maxsplit=1)[0]
    try:
        value = int(first)
    except ValueError:
        return None
    return value if value > 0 else None


def _err_message(err: AppError) -> str:
    """Translate AppError into an Arabic, user-facing message."""
    mapping = {
        AppError.FORBIDDEN: "🚫 ليس لديك صلاحية لتنفيذ هذا الأمر.",
        AppError.NOT_FOUND: "🔍 المستخدم المحدد غير موجود.",
        AppError.INVALID_INPUT: "⚠️ مدخل غير صالح (تحقق من user_id وأنك لا تستهدف نفسك).",
        AppError.CONFLICT: "↻ الحالة المطلوبة موجودة سلفاً (مثل: المستخدم أدمن نشط بالفعل).",
        AppError.UNAVAILABLE: "⏳ خدمة قاعدة البيانات غير متاحة مؤقتاً. حاول بعد قليل.",
        AppError.INTERNAL: "❌ خطأ داخلي غير متوقع. راجع سجل الخادم.",
    }
    return mapping.get(err, f"❌ خطأ غير معروف: {err.name}")


# ── /banuser ────────────────────────────────────────────────────────────────


@router.message(Command("banuser"))
async def cmd_ban_user(
    message: Message,
    command: CommandObject,
    bot: DepsBot,
) -> None:
    """Usage: /banuser <user_id> [reason]."""
    if not message.from_user:
        return

    args_text = command.args or ""
    target_id = _parse_user_id(args_text)
    if target_id is None:
        await message.answer(
            "📝 الصيغة الصحيحة:\n<code>/banuser 123456789 [سبب اختياري]</code>",
            parse_mode="HTML",
        )
        return

    # Optional reason = everything after the user_id.
    parts = args_text.strip().split(maxsplit=1)
    reason: str | None = parts[1] if len(parts) > 1 else None

    use_case: ManageUsersUseCase = bot.resolve(ManageUsersUseCase)
    result = await use_case.ban_user(
        actor_id=UserId(str(message.from_user.id)),
        target_user_id=UserId(str(target_id)),
        reason=reason,
    )

    if isinstance(result, Err):
        await message.answer(_err_message(result.unwrap_err()))
        return

    outcome = result.unwrap()
    await message.answer(
        f"🚫 تم حظر المستخدم <code>{int(outcome.user_id)}</code>.\n"
        f"📋 معرّف التدقيق: <code>{outcome.audit_event_id}</code>",
        parse_mode="HTML",
    )
    logger.info(
        "[AdminUsers] banned user_id=%d by actor=%d reason=%r",
        target_id,
        message.from_user.id,
        reason,
    )


# ── /unbanuser ──────────────────────────────────────────────────────────────


@router.message(Command("unbanuser"))
async def cmd_unban_user(
    message: Message,
    command: CommandObject,
    bot: DepsBot,
) -> None:
    """Usage: /unbanuser <user_id>."""
    if not message.from_user:
        return

    target_id = _parse_user_id(command.args)
    if target_id is None:
        await message.answer(
            "📝 الصيغة الصحيحة:\n<code>/unbanuser 123456789</code>",
            parse_mode="HTML",
        )
        return

    use_case: ManageUsersUseCase = bot.resolve(ManageUsersUseCase)
    result = await use_case.unban_user(
        actor_id=UserId(str(message.from_user.id)),
        target_user_id=UserId(str(target_id)),
    )

    if isinstance(result, Err):
        await message.answer(_err_message(result.unwrap_err()))
        return

    outcome = result.unwrap()
    await message.answer(
        f"✅ تم فك حظر المستخدم <code>{int(outcome.user_id)}</code>.\n"
        f"📋 معرّف التدقيق: <code>{outcome.audit_event_id}</code>",
        parse_mode="HTML",
    )
    logger.info(
        "[AdminUsers] unbanned user_id=%d by actor=%d",
        target_id,
        message.from_user.id,
    )


# ── /grantadmin ─────────────────────────────────────────────────────────────


@router.message(Command("grantadmin"))
async def cmd_grant_admin(
    message: Message,
    command: CommandObject,
    bot: DepsBot,
) -> None:
    """Usage: /grantadmin <user_id>.

    Promotes a user to SUB_ADMIN.  Only callable by SUPER_ADMIN.
    """
    if not message.from_user:
        return

    target_id = _parse_user_id(command.args)
    if target_id is None:
        await message.answer(
            "📝 الصيغة الصحيحة:\n<code>/grantadmin 123456789</code>",
            parse_mode="HTML",
        )
        return

    use_case: ManageUsersUseCase = bot.resolve(ManageUsersUseCase)
    result = await use_case.grant_admin(
        actor_id=UserId(str(message.from_user.id)),
        target_user_id=UserId(str(target_id)),
        role=AdminRole.SUB_ADMIN,
    )

    if isinstance(result, Err):
        await message.answer(_err_message(result.unwrap_err()))
        return

    outcome = result.unwrap()
    await message.answer(
        f"⭐ تمت ترقية المستخدم إلى مشرف فرعي.\n"
        f"👤 user_id: <code>{int(outcome.new_admin_user_id)}</code>\n"
        f"🎖 دور: <b>{outcome.role.value}</b>\n"
        f"📋 معرّف التدقيق: <code>{outcome.audit_event_id}</code>",
        parse_mode="HTML",
    )
    logger.info(
        "[AdminUsers] granted SUB_ADMIN to user_id=%d by actor=%d",
        target_id,
        message.from_user.id,
    )


# ── /revokeadmin ────────────────────────────────────────────────────────────


@router.message(Command("revokeadmin"))
async def cmd_revoke_admin(
    message: Message,
    command: CommandObject,
    bot: DepsBot,
) -> None:
    """Usage: /revokeadmin <user_id>.

    Soft-deletes an admin (sets is_active=FALSE).  SUPER_ADMIN only.
    A SUPER_ADMIN cannot revoke their own privileges (use-case guard).
    """
    if not message.from_user:
        return

    target_id = _parse_user_id(command.args)
    if target_id is None:
        await message.answer(
            "📝 الصيغة الصحيحة:\n<code>/revokeadmin 123456789</code>",
            parse_mode="HTML",
        )
        return

    use_case: ManageUsersUseCase = bot.resolve(ManageUsersUseCase)
    result = await use_case.revoke_admin(
        actor_id=UserId(str(message.from_user.id)),
        target_admin_id=UserId(str(target_id)),
    )

    if isinstance(result, Err):
        await message.answer(_err_message(result.unwrap_err()))
        return

    outcome = result.unwrap()
    await message.answer(
        f"⚠️ تم سحب صلاحية الإدارة.\n"
        f"👤 user_id: <code>{int(outcome.revoked_admin_user_id)}</code>\n"
        f"📋 معرّف التدقيق: <code>{outcome.audit_event_id}</code>",
        parse_mode="HTML",
    )
    logger.info(
        "[AdminUsers] revoked admin from user_id=%d by actor=%d",
        target_id,
        message.from_user.id,
    )


# ── /adminhelp ──────────────────────────────────────────────────────────────

_HELP_TEXT = """\
🛡 <b>أوامر الأدمن المتوفرة</b>

<b>إدارة المستخدمين</b> (أي أدمن نشط):
• <code>/banuser ID [سبب]</code> — حظر مستخدم
• <code>/unbanuser ID</code> — فك حظر

<b>إدارة المشرفين</b> (super_admin فقط):
• <code>/grantadmin ID</code> — ترقية لمشرف فرعي
• <code>/revokeadmin ID</code> — سحب صلاحية الإدارة

<b>إدارة الطابور والحصّادة</b>:
• <code>/queue</code> — عرض آخر 15 عنصر بالطابور
• <code>/requeue queue_id</code> — إعادة تشغيل عنصر
• <code>/enqueue_book book_id</code> — إضافة كتاب يدوي للحصاد

<b>اللوحة الرئيسية</b>:
• <code>/admin</code> — لوحة الإحصائيات والفئات
"""


@router.message(Command("adminhelp"))
async def cmd_admin_help(message: Message) -> None:
    """List all admin commands.  No role guard — any user can see the list."""
    await message.answer(_HELP_TEXT, parse_mode="HTML")
