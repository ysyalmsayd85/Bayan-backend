"""presentation/handlers/categories_handler.py.

Category browser handler with optimized pagination + caching & smart back navigation.
"""

from __future__ import annotations

import logging
import time
from typing import Any, cast

from aiogram import Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramNetworkError
from aiogram.filters.callback_data import CallbackData
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from application.admin.manage_categories_use_case import ManageCategoriesUseCase
from application.ports.repositories.book_repo import BookRepo
from domain.entities.category import Category
from infrastructure.bootstrap import DepsBot

# ✅ تم إضافة NavigationCallback هنا لتنظيم الرجوع إلى القائمة الترحيبية
from presentation.telegram.handlers.callbacks import BookActionCallback, CategoryActionCallback, NavigationCallback

# PHASE 4 FIX (F401): Ok was imported but never used — removed.
from shared.result import Err

logger = logging.getLogger(__name__)

router = Router(name="categories")

ROOT_CAT_ID: int = 0
_KEYBOARD_COLUMNS: int = 2

# ✅ تم رفع العدد إلى 25 كتاباً بناءً على طلبك
BOOKS_PER_PAGE: int = 25

# ✅ Cache للتصنيفات لتحسين الأداء
_CATEGORY_CACHE: list[Category] | None = None
_CATEGORY_CACHE_TIME: float = 0
_CATEGORY_CACHE_TTL: int = 60  # ثانية


# ─────────────────────────────────────────────────────────────
# Callback Pagination
# ─────────────────────────────────────────────────────────────
class CategoryBookPageCallback(CallbackData, prefix="cat_books"):
    """Callback data for category book page navigation."""

    cat_id: int
    page: int


# ─────────────────────────────────────────────────────────────
# BookActionCallback import (PHASE 4 FIX: removed try/except fallback)
# ─────────────────────────────────────────────────────────────


# ─────────────────────────────────────────────────────────────
# جلب الكتب بمرونة
# ─────────────────────────────────────────────────────────────
async def _get_books_for_category(book_repo: object, cat_id: int) -> list[Any]:
    possible_methods = [
        "get_books_by_category",
        "get_by_category",
        "get_books_by_category_id",
        "get_by_category_id",
        "find_by_category",
        "get_all_by_category",
    ]

    for method_name in possible_methods:
        method = getattr(book_repo, method_name, None)

        if method and callable(method):
            try:
                result = await method(cat_id)

                if hasattr(result, "unwrap"):
                    return result.unwrap()

                elif hasattr(result, "is_ok") and result.is_ok():
                    return result.value

                return result if isinstance(result, list) else []

            except (TelegramNetworkError, TelegramAPIError) as e:
                logger.error(
                    "[Categories] Error calling %s: %s",
                    method_name,
                    e,
                )

    return []


# ─────────────────────────────────────────────────────────────
# Keyboard الفئات
# ─────────────────────────────────────────────────────────────
def _build_category_keyboard(
    categories: list[Category],
    back_to_cat_id: int | None,
) -> InlineKeyboardMarkup:

    buttons = [
        InlineKeyboardButton(
            text=cat.name,
            callback_data=CategoryActionCallback(
                action="browse",
                cat_id=cat.id,
            ).pack(),
        )
        for cat in categories
    ]

    rows = [buttons[i : i + _KEYBOARD_COLUMNS] for i in range(0, len(buttons), _KEYBOARD_COLUMNS)]

    # 🏠 إذا كنا في أي قسم فرعي، يظهر زر رجوع أو الرئيسية العاديين
    if back_to_cat_id is not None:
        rows.append(
            [
                InlineKeyboardButton(
                    text="🏠 الرئيسية" if back_to_cat_id == ROOT_CAT_ID else "◀ رجوع",
                    callback_data=CategoryActionCallback(
                        action="back",
                        cat_id=back_to_cat_id,
                    ).pack(),
                )
            ]
        )
    else:
        # 🔙 أما إذا كنا في صفحة "الفئات الرئيسية" (Root)، نضيف زر يرجعنا للقائمة الترحيبية التفاعلية للبوت!
        rows.append(
            [
                InlineKeyboardButton(
                    text="◀ العودة للقائمة الرئيسية", callback_data=NavigationCallback(destination="main_menu").pack()
                )
            ]
        )

    return InlineKeyboardMarkup(inline_keyboard=rows)


# ─────────────────────────────────────────────────────────────
# النص العلوي للفئات
# ─────────────────────────────────────────────────────────────
def _format_category_list_text(
    current_cat: Category | None,
) -> str:

    if current_cat is None:
        return "📚 <b>الفئات الرئيسية</b>\n\nاختر فئة لعرض محتوياتها:"

    return f"📁 <b>{current_cat.name}</b>\n\nاختر فئة فرعية لعرض محتوياتها:"


# ─────────────────────────────────────────────────────────────
# تحميل التصنيفات مع Cache
# ─────────────────────────────────────────────────────────────
async def _load_categories(
    callback: CallbackQuery,
) -> tuple[list[Category], dict[int, Category]] | None:

    global _CATEGORY_CACHE
    global _CATEGORY_CACHE_TIME

    now = time.time()

    if _CATEGORY_CACHE is not None and now - _CATEGORY_CACHE_TIME < _CATEGORY_CACHE_TTL:
        cached = _CATEGORY_CACHE
        return cached, {c.id: c for c in cached}

    if callback.bot is None:
        return None

    deps_bot = cast(DepsBot, callback.bot)

    use_case = deps_bot.resolve(ManageCategoriesUseCase)

    result = await use_case.get_all_categories()

    if isinstance(result, Err):
        logger.error(
            "[Categories] Failed loading categories: %s",
            result.error,
        )

        if isinstance(callback.message, Message):
            await callback.message.answer("⚠️ تعذر تحميل التصنيفات.")

        return None

    categories = result.unwrap()

    _CATEGORY_CACHE = categories
    _CATEGORY_CACHE_TIME = now

    return categories, {c.id: c for c in categories}


# ─────────────────────────────────────────────────────────────
# تعديل الرسالة بأمان
# ─────────────────────────────────────────────────────────────
async def _safe_edit_message(
    message: Message,
    text: str,
    reply_markup: InlineKeyboardMarkup,
) -> None:

    try:
        await message.edit_text(
            text,
            reply_markup=reply_markup,
            parse_mode="HTML",
        )

    except TelegramBadRequest as e:
        if "message is not modified" in str(e):
            return

        logger.warning(
            "[Categories] TelegramBadRequest: %s",
            e,
        )

    except (TelegramNetworkError, TelegramAPIError) as e:
        logger.exception(
            "[Categories] Unexpected edit error: %s",
            e,
        )


# ─────────────────────────────────────────────────────────────
# عرض الفئات
# ─────────────────────────────────────────────────────────────
async def _render_category_view(
    callback: CallbackQuery,
    current_cat: Category | None,
    children: list[Category],
    back_target: int | None,
) -> None:

    if not isinstance(callback.message, Message):
        return

    # إذا لا يوجد فئات فرعية اعرض الكتب
    if not children and current_cat is not None:
        await _render_books_view(
            callback,
            current_cat.id,
            page=1,
        )
        return

    text = _format_category_list_text(current_cat)

    keyboard = _build_category_keyboard(
        children,
        back_target,
    )

    await _safe_edit_message(
        callback.message,
        text,
        keyboard,
    )


# ─────────────────────────────────────────────────────────────
# عرض الكتب
# ─────────────────────────────────────────────────────────────
async def _render_books_view(
    callback: CallbackQuery,
    cat_id: int,
    page: int,
) -> None:

    if not isinstance(callback.message, Message):
        return

    if callback.bot is None:
        return

    deps_bot = cast(DepsBot, callback.bot)

    load_result = await _load_categories(callback)

    if load_result is None:
        return

    _, cat_index = load_result

    current_cat = cat_index.get(cat_id)

    if current_cat is None:
        await callback.message.edit_text("⚠️ الفئة غير موجودة.")
        return

    back_target = ROOT_CAT_ID if current_cat.parent_id is None else current_cat.parent_id

    try:
        book_repo = deps_bot.resolve(BookRepo)  # type: ignore[type-abstract]

    except (TelegramNetworkError, TelegramAPIError) as e:
        logger.exception(
            "[Categories] Failed getting BookRepo: %s",
            e,
        )

        await callback.message.edit_text("⚠️ خطأ داخلي أثناء تحميل الكتب.")

        return

    books = await _get_books_for_category(
        book_repo,
        cat_id,
    )

    total_books = len(books)

    # لا يوجد كتب
    if total_books == 0:
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="🏠 الرئيسية" if back_target == ROOT_CAT_ID else "◀ رجوع",
                        callback_data=CategoryActionCallback(
                            action="back",
                            cat_id=back_target,
                        ).pack(),
                    )
                ]
            ]
        )

        await _safe_edit_message(
            callback.message,
            (f"📁 <b>{current_cat.name}</b>\n\nلا توجد كتب حالياً في هذا القسم."),
            keyboard,
        )

        return

    # حساب الصفحات
    total_pages = (total_books + BOOKS_PER_PAGE - 1) // BOOKS_PER_PAGE

    page = max(1, min(page, total_pages))

    start_idx = (page - 1) * BOOKS_PER_PAGE
    end_idx = start_idx + BOOKS_PER_PAGE

    page_books = books[start_idx:end_idx]

    text = f"📁 <b>{current_cat.name}</b>\n📚 عدد الكتب: {total_books}\n\nالصفحة {page} من {total_pages}"

    keyboard_rows = []

    # أزرار الكتب
    for book in page_books:
        book_id = getattr(book, "id", None)

        if book_id is None:
            continue

        title = getattr(
            book,
            "title",
            getattr(book, "name", "كتاب"),
        )

        author = getattr(book, "author", None)

        button_text = f"📘 {title}"

        if author:
            button_text += f" - {author}"

        if len(button_text) > 45:
            button_text = button_text[:42] + "..."

        try:
            callback_data = BookActionCallback(
                action="view",
                book_id=book_id,
            ).pack()

        except (TelegramNetworkError, TelegramAPIError) as e:
            logger.warning(
                "[Categories] Failed packing callback for book %s: %s",
                book_id,
                e,
            )

            continue

        keyboard_rows.append(
            [
                InlineKeyboardButton(
                    text=button_text,
                    callback_data=callback_data,
                )
            ]
        )

    # أزرار التنقل
    nav_row = []

    if page > 1:
        nav_row.append(
            InlineKeyboardButton(
                text="◀ السابق",
                callback_data=CategoryBookPageCallback(
                    cat_id=cat_id,
                    page=page - 1,
                ).pack(),
            )
        )

    nav_row.append(
        InlineKeyboardButton(
            text=f"📄 {page}/{total_pages}",
            callback_data="ignore_page_click",
        )
    )

    if page < total_pages:
        nav_row.append(
            InlineKeyboardButton(
                text="التالي ▶",
                callback_data=CategoryBookPageCallback(
                    cat_id=cat_id,
                    page=page + 1,
                ).pack(),
            )
        )

    keyboard_rows.append(nav_row)

    # زر الرجوع
    keyboard_rows.append(
        [
            InlineKeyboardButton(
                text="🏠 الرئيسية" if back_target == ROOT_CAT_ID else "◀ رجوع",
                callback_data=CategoryActionCallback(
                    action="back",
                    cat_id=back_target,
                ).pack(),
            )
        ]
    )

    reply_markup = InlineKeyboardMarkup(inline_keyboard=keyboard_rows)

    await _safe_edit_message(
        callback.message,
        text,
        reply_markup,
    )


# ─────────────────────────────────────────────────────────────
# معالج الفئات
# ─────────────────────────────────────────────────────────────
@router.callback_query(CategoryActionCallback.filter())
async def handle_category_action(
    callback: CallbackQuery,
    callback_data: CategoryActionCallback,
) -> None:
    """Route category navigation callbacks to the appropriate view."""
    await callback.answer()

    target_cat_id = callback_data.cat_id

    load_result = await _load_categories(callback)

    if load_result is None:
        return

    all_categories, cat_index = load_result

    # ✅ الرئيسية
    if target_cat_id == ROOT_CAT_ID:
        current_cat = None

        children = [c for c in all_categories if c.parent_id is None]

        # ✅ تم تعديلها إلى None لكي تظهر كبسة العودة للترحيبية!
        back_target = None

    else:
        current_cat = cat_index.get(target_cat_id)

        if current_cat is None:
            if isinstance(callback.message, Message):
                await callback.message.edit_text("⚠️ الفئة غير موجودة.")

            return

        children = [c for c in all_categories if c.parent_id == target_cat_id]

        back_target = ROOT_CAT_ID if current_cat.parent_id is None else current_cat.parent_id

    await _render_category_view(
        callback,
        current_cat,
        children,
        back_target,
    )


# ─────────────────────────────────────────────────────────────
# Pagination
# ─────────────────────────────────────────────────────────────
@router.callback_query(CategoryBookPageCallback.filter())
async def handle_book_pagination(
    callback: CallbackQuery,
    callback_data: CategoryBookPageCallback,
) -> None:
    """Handle pagination navigation for category book lists."""
    await callback.answer()

    await _render_books_view(
        callback,
        callback_data.cat_id,
        callback_data.page,
    )


# ─────────────────────────────────────────────────────────────
# Ignore button
# ─────────────────────────────────────────────────────────────
@router.callback_query(lambda c: c.data == "ignore_page_click")
async def ignore_callback(
    callback: CallbackQuery,
) -> None:
    """Silently acknowledge an unactionable button press."""
    await callback.answer()
