"""Admin command handlers for the harvest queue.

Commands:
  /queue          — Show the last 15 queue items (any status).
  /requeue <id>   — Reset a queue item back to 'queued'.
  /enqueue_book <id> — Manually enqueue a book for harvest.

SQLAlchemy variant (S8): uses sessions directly for admin read views.
"""

from __future__ import annotations

import logging
import uuid

from aiogram import Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramNetworkError
from aiogram.filters import Command, CommandObject
from aiogram.types import Message
from sqlalchemy import text

from application.ports.repositories.admin_repo import AdminRepo
from application.ports.repositories.daily_queue_repo import DailyQueueRepo
from domain.entities.admin import AdminRole
from domain.entities.book_request import RequestStatus
from domain.entities.daily_queue_item import DailyQueueItem, QueueSource
from infrastructure.bootstrap import DepsBot
from infrastructure.database.engine import get_async_session_factory
from shared.constants import DEFAULT_TENANT_ID
from shared.ids import BookId, QueueId, UserId
from shared.result import Err, Ok
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)

router: Router = Router(name="admin_queue")

_ALLOWED_ROLES = frozenset({AdminRole.SUPER_ADMIN, AdminRole.SUB_ADMIN})

_LIST_RECENT_SQL = text("""
    SELECT id, book_id, source, status, retries, title, author, added_date
    FROM daily_download_queue
    ORDER BY added_date DESC
    LIMIT 15
""")

_FIND_BY_PREFIX_SQL = text("""
    SELECT id, status FROM daily_download_queue
    WHERE id LIKE :prefix
    LIMIT 2
""")

_FETCH_BOOK_META_SQL = text("""
    SELECT title, author FROM books WHERE id = :book_id
""")


async def _ensure_admin(message: Message, bot: DepsBot) -> bool:
    if not message.from_user:
        return False
    admin_repo: AdminRepo = bot.resolve(AdminRepo)  # type: ignore[type-abstract]
    result = await admin_repo.get_by_id(UserId(str(message.from_user.id)))
    if isinstance(result, Ok):
        admin = result.unwrap()
        if admin.is_active and admin.role in _ALLOWED_ROLES:
            return True
    await message.answer("🚫 ليس لديك صلاحية الوصول لأوامر الطابور.")
    return False


def _emoji_for_status(status: str) -> str:
    return {
        "pending": "🟡",
        "queued": "📥",
        "processing": "⚙️",
        "fulfilled": "✅",
        "failed": "⚠️",
        "rejected": "🛑",
    }.get(status, "❓")


@router.message(Command("queue"))
async def cmd_queue(message: Message, bot: DepsBot) -> None:
    """Show the 15 most recently added queue items."""
    if not await _ensure_admin(message, bot):
        return

    factory = get_async_session_factory()
    try:
        async with factory() as session:
            result = await session.execute(_LIST_RECENT_SQL)
            rows = result.all()
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.error("[AdminQueue] /queue DB error: %s", exc, exc_info=True)
        await message.answer("⚠️ تعذّر قراءة الطابور.")
        return

    if not rows:
        await message.answer("📭 الطابور فاضي حالياً.")
        return

    lines = ["🔁 <b>آخر 15 عنصر في الطابور</b>\n"]
    for r in rows:
        title_short = (r.title or "—")[:40]
        author_short = (r.author or "—")[:25]
        lines.append(
            f"{_emoji_for_status(r.status)} "
            f"<code>{r.id[:8]}</code> · "
            f"book=<code>{r.book_id}</code> · "
            f"retries={r.retries} · "
            f"<i>{r.source}</i>\n"
            f"   📖 <b>{title_short}</b> — ✍️ {author_short}"
        )
    lines.append("\n<i>💡 لإعادة تشغيل عنصر فاشل: <code>/requeue &lt;أول 8 أحرف من الـ id&gt;</code></i>")

    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("requeue"))
async def cmd_requeue(
    message: Message,
    command: CommandObject,
    bot: DepsBot,
) -> None:
    """Reset a queue item to status='queued' so the worker retries it."""
    if not await _ensure_admin(message, bot):
        return

    raw_prefix = (command.args or "").strip()
    if not raw_prefix:
        await message.answer(
            "📝 الصيغة الصحيحة:\n"
            "<code>/requeue &lt;queue_id_prefix&gt;</code>\n\n"
            "استخدم <code>/queue</code> لمعرفة الـ IDs.",
            parse_mode="HTML",
        )
        return

    factory = get_async_session_factory()
    try:
        async with factory() as session:
            result = await session.execute(_FIND_BY_PREFIX_SQL, {"prefix": f"{raw_prefix}%"})
            rows = result.all()
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.error("[AdminQueue] /requeue lookup error: %s", exc, exc_info=True)
        await message.answer("⚠️ تعذّر البحث في الطابور.")
        return

    if not rows:
        await message.answer("🔍 ما لقيت عنصر بهذا الـ ID.")
        return
    if len(rows) > 1:
        await message.answer("⚠️ هذا الـ prefix يطابق أكثر من عنصر. استخدم أحرف إضافية لتحديد العنصر بدقة.")
        return

    target = rows[0]
    queue_repo: DailyQueueRepo = bot.resolve(DailyQueueRepo)  # type: ignore[type-abstract]
    result = await queue_repo.mark_status(
        QueueId(target.id),
        RequestStatus.QUEUED,
    )

    if isinstance(result, Err):
        err = result.unwrap_err()
        await message.answer(
            f"❌ فشل إعادة التشغيل: <b>{err.name}</b>\n<i>الحالة الحالية: {target.status}</i>",
            parse_mode="HTML",
        )
        return

    await message.answer(
        f"✅ تمت إعادة العنصر للطابور.\n"
        f"🆔 <code>{target.id[:8]}</code>\n"
        f"📉 الحالة السابقة: <i>{target.status}</i> → <b>queued</b>",
        parse_mode="HTML",
    )
    logger.info(
        "[AdminQueue] requeued qid=%s (was %s) by actor=%d",
        target.id,
        target.status,
        message.from_user.id if message.from_user else 0,
    )


@router.message(Command("enqueue_book"))
async def cmd_enqueue_book(
    message: Message,
    command: CommandObject,
    bot: DepsBot,
) -> None:
    """Manually enqueue an existing book from the `books` table for harvest."""
    if not await _ensure_admin(message, bot):
        return

    raw = (command.args or "").strip()
    try:
        book_id_int = int(raw)
    except ValueError:
        await message.answer(
            "📝 الصيغة الصحيحة:\n"
            "<code>/enqueue_book &lt;book_id&gt;</code>\n\n"
            "الكتاب يجب أن يكون موجوداً في جدول <code>books</code> أولاً.",
            parse_mode="HTML",
        )
        return

    if book_id_int <= 0:
        await message.answer("⚠️ book_id يجب أن يكون رقماً موجباً.")
        return

    factory = get_async_session_factory()
    try:
        async with factory() as session:
            row = (await session.execute(_FETCH_BOOK_META_SQL, {"book_id": book_id_int})).one_or_none()
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.error("[AdminQueue] /enqueue_book DB error: %s", exc, exc_info=True)
        await message.answer("⚠️ تعذّر قراءة بيانات الكتاب.")
        return

    if row is None:
        await message.answer(
            f"🔍 لا يوجد كتاب بـ book_id = <code>{book_id_int}</code> في جدول books.",
            parse_mode="HTML",
        )
        return

    title = (row.title or "غير معروف").strip()
    author = (row.author or "غير معروف").strip()

    item = DailyQueueItem(
        tenant_id=TenantContext.get() or DEFAULT_TENANT_ID,
        id=QueueId(uuid.uuid4().hex),
        book_id=BookId(book_id_int),
        source=QueueSource.MANUAL.value,
        status=RequestStatus.QUEUED,
        title=title,
        author=author,
    )

    queue_repo: DailyQueueRepo = bot.resolve(DailyQueueRepo)  # type: ignore[type-abstract]
    result = await queue_repo.enqueue(item)

    if isinstance(result, Err):
        err = result.unwrap_err()
        if err.name == "CONFLICT":
            await message.answer(
                "⚠️ هذا الكتاب موجود بالفعل في الطابور بحالة نشطة. إذا تبيه يعاد، استخدم <code>/requeue</code>.",
                parse_mode="HTML",
            )
        else:
            await message.answer(f"❌ فشلت الإضافة: <b>{err.name}</b>", parse_mode="HTML")
        return

    await message.answer(
        f"📥 تمت إضافة الكتاب إلى طابور الحصاد.\n"
        f"📖 <b>{title}</b>\n"
        f"✍️ {author}\n"
        f"🆔 <code>{item.id[:8]}</code>\n"
        f"📚 book_id: <code>{book_id_int}</code>",
        parse_mode="HTML",
    )
    logger.info(
        "[AdminQueue] manual enqueue book_id=%d title=%r by actor=%d",
        book_id_int,
        title,
        message.from_user.id if message.from_user else 0,
    )
