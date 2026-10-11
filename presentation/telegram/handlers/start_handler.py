"""presentation/handlers/start_handler.py — Zamzam Library Bot.

Entry point for /start command and main menu navigation.
PHASE 18 FIX: Added bot: DepsBot parameter to handle_start
PHASE 4 FIX: Added InaccessibleMessage guard for main_menu navigation.
"""

from __future__ import annotations

import dataclasses
import logging
from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramNetworkError
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from aiogram.types import (
    User as TgUser,
)

from application.ports.repositories.user_repo import UserRepo
from config.conv_states import SEARCH_QUERY
from domain.entities.user import User
from domain.entities.user_profile import UserProfile
from infrastructure.bootstrap import DepsBot
from presentation.telegram.handlers.callbacks import CategoryActionCallback, NavigationCallback
from shared.constants import DEFAULT_TENANT_ID
from shared.ids import UserId
from shared.result import Err, Ok
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)

router: Router = Router(name="start")

# ── Welcome messages ───────────────────────────────────────────────────────────

_WELCOME_NEW = """\
🌟 <b>أهلاً وسهلاً بك في مكتبة زمزم!</b> 📚

أنا <b>زمزم</b> — أمينة مكتبتك الشخصية ✨
عندي آلاف الكتب وأنا هنا عشانك — سواء تدور كتاب، تبي توصية، أو بس تتحدث عن رواية أعجبتك.

<b>وش تبي تسوي؟</b> 👇\
"""

_WELCOME_RETURNING = """\
🌙 <b>أهلاً بعودتك يا {name}!</b> تشرّفت بزيارتك الثانية 😊

المكتبة شغّالة على أتم وجه — اسأل أو ابحث وأنا معاك 📖

<b>وش تبي اليوم؟</b> 👇\
"""

_WELCOME_FALLBACK = """\
🌟 <b>أهلاً بك في مكتبة زمزم!</b> 📚

أنا <b>زمزم</b> — جاهزة أساعدك تلقى كتابك المثالي 🔍

<b>اختر من القائمة:</b> 👇\
"""

# ── Internal Helpers ──────────────────────────────────────────


def _build_welcome_keyboard() -> InlineKeyboardMarkup:
    """Build the main menu inline keyboard."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="ابحث عن كتاب 🔍",
                    callback_data=NavigationCallback(destination="search").pack(),
                ),
                InlineKeyboardButton(
                    text="طلب كتاب جديد 📬",
                    callback_data=NavigationCallback(destination="request_book").pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="تحدث مع زمزم 💬",
                    callback_data=NavigationCallback(destination="chat").pack(),
                ),
                InlineKeyboardButton(
                    text="قائمة الأقسام 📂",
                    callback_data=CategoryActionCallback(action="browse", cat_id=0).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="مساعدة 💡",
                    callback_data=NavigationCallback(destination="help").pack(),
                ),
            ],
        ]
    )


async def _upsert_user_data(tg_user: TgUser, user_repo: UserRepo) -> bool:
    """Handle user persistence logic. Returns True if user was returning."""
    user_id = UserId(str(tg_user.id))
    now = datetime.now(tz=UTC)
    full_name = f"{tg_user.first_name or ''} {tg_user.last_name or ''}".strip()

    existing_result = await user_repo.get_by_id(user_id)
    is_returning = False

    if isinstance(existing_result, Ok):
        old_user = existing_result.unwrap()
        if old_user.profile is None:
            # Guard against a partial row with no profile (no assert crash).
            profile = UserProfile(
                tenant_id=old_user.tenant_id or TenantContext.get() or DEFAULT_TENANT_ID,
                user_id=user_id,
                username=tg_user.username,
                full_name=full_name,
                created_at=now,
            )
            user = User(
                tenant_id=old_user.tenant_id or TenantContext.get() or DEFAULT_TENANT_ID,
                id=user_id,
                profile=profile,
            )
        else:
            updated_profile = dataclasses.replace(
                old_user.profile,
                username=tg_user.username,
                full_name=full_name,
            )
            user = dataclasses.replace(old_user, profile=updated_profile)
        is_returning = True
    else:
        profile = UserProfile(
            tenant_id=TenantContext.get() or DEFAULT_TENANT_ID,
            user_id=user_id,
            username=tg_user.username,
            full_name=full_name,
            created_at=now,
        )
        user = User(tenant_id=TenantContext.get() or DEFAULT_TENANT_ID, id=user_id, profile=profile)

    save_result = await user_repo.save(user)
    if isinstance(save_result, Err):
        logger.warning("[StartHandler] Save failed for user_id=%s: %s", tg_user.id, save_result.unwrap_err())

    return is_returning


# ── Handlers ─────────────────────────────────────────────────


@router.message(Command("start"))
async def handle_start(message: Message, state: FSMContext, bot: DepsBot) -> None:
    """Entry point for /start command."""
    await state.clear()

    if not message.from_user:
        return

    user_repo: UserRepo = bot.resolve(UserRepo)  # type: ignore[type-abstract]

    is_returning = await _upsert_user_data(message.from_user, user_repo)

    if is_returning:
        safe_name = (message.from_user.first_name or "صديقي").replace("<", "").replace(">", "")
        welcome_text = _WELCOME_RETURNING.format(name=safe_name)
    else:
        welcome_text = _WELCOME_NEW

    try:
        await message.answer(
            text=welcome_text,
            parse_mode="HTML",
            reply_markup=_build_welcome_keyboard(),
        )
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.error("[StartHandler] Failed to send welcome: %s", exc)
        await message.answer(_WELCOME_FALLBACK, parse_mode="HTML")


@router.callback_query(NavigationCallback.filter(F.destination.in_({"search", "chat", "request_book", "main_menu"})))
async def handle_navigation(callback: CallbackQuery, callback_data: NavigationCallback, state: FSMContext) -> None:
    """Handle main menu navigation via inline buttons."""
    await callback.answer()
    dest = callback_data.destination
    if not callback.message:
        return

    # 🔙 الرجوع السلس للقائمة الترحيبية واستبدال رسالة الفئات بها
    if dest == "main_menu":
        await state.clear()
        safe_name = (callback.from_user.first_name or "صديقي").replace("<", "").replace(">", "")
        welcome_text = _WELCOME_RETURNING.format(name=safe_name)
        # PHASE 4 FIX (PHASE 18 pattern): callback.message may be
        # InaccessibleMessage (deleted/expired) — guard before edit_text.
        if not isinstance(callback.message, Message):
            return
        try:
            await callback.message.edit_text(
                text=welcome_text,
                parse_mode="HTML",
                reply_markup=_build_welcome_keyboard(),
            )
        except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
            logger.error("[StartHandler] Failed to edit back to main menu: %s", exc)
            # edit_text failed (content unchanged / message gone) — send fresh
            try:
                await callback.message.answer(
                    text=_WELCOME_FALLBACK,
                    parse_mode="HTML",
                    reply_markup=_build_welcome_keyboard(),
                )
            except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as e:
                # تسجيل الخطأ بدون مقاطعة التدفق الطبيعي
                logger.debug("Ignored non-critical exception in start_handler: %s", e, exc_info=True)

    elif dest == "search":
        await state.set_state(str(SEARCH_QUERY))  # SEARCH_QUERY is a State, use it directly (no str())
        if isinstance(callback.message, Message):
            await callback.message.answer("🔍 <b>أرسل لي اسم الكتاب أو المؤلف الذي تبحث عنه:</b>", parse_mode="HTML")

    elif dest == "chat":
        await state.clear()
        if isinstance(callback.message, Message):
            await callback.message.answer("💬 <b>أنا جاهزة! تفضل، كيف أقدر أساعدك اليوم؟</b>", parse_mode="HTML")

    elif dest == "request_book":
        if isinstance(callback.message, Message):
            await callback.message.answer(
                "📬 <b>إذا لم تجد كتابك، أرسل اسمه لي وسأبحث عنه في المصادر الخارجية.</b>", parse_mode="HTML"
            )
