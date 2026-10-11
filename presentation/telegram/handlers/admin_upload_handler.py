"""Admin Upload Handler — SQLAlchemy variant (S8).

Uses sessions directly for admin book operations. Category lookups
still go through the CategoryRepo port.

BAYAN MIGRATION: After inserting the book record, the handler downloads
the file from Telegram and uploads it to Cloudflare R2 so the book has
a universal file_url accessible from Web/Mobile.
"""

import logging
import re
from datetime import datetime
from typing import cast

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramNetworkError
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from sqlalchemy import text

from application.ports.external.file_storage_port import FileStoragePort
from application.ports.repositories.admin_repo import AdminRepo
from application.ports.repositories.category_repo import CategoryRepo
from domain.entities.admin import AdminRole
from domain.services.book_hash import generate_book_hash
from infrastructure.bootstrap import DepsBot
from infrastructure.database.engine import get_async_session_factory
from shared.ids import UserId
from shared.result import Err, Ok

logger = logging.getLogger("zamzam.admin_upload")
router = Router(name="admin_upload")

_ALLOWED_ROLES = frozenset({AdminRole.SUPER_ADMIN, AdminRole.SUB_ADMIN})

MAX_DESCRIPTION_LENGTH = 1200
MIN_TEXT_LENGTH = 2

ALLOWED_EXTENSIONS = (".pdf", ".epub", ".mobi")

ALLOWED_MIME_TYPES = {
    "application/pdf",
    "application/epub+zip",
    "application/x-mobipocket-ebook",
    "application/octet-stream",
}


class AdminUploadStates(StatesGroup):
    waiting_for_title = State()
    waiting_for_author = State()
    waiting_for_description = State()
    waiting_for_year = State()
    waiting_for_main_category = State()
    waiting_for_subcategory = State()


async def _is_admin(bot: Bot, telegram_user_id: int) -> bool:
    """Verify the calling user is an active admin via the central AdminRepo (D6)."""
    try:
        deps_bot = cast(DepsBot, bot)
        admin_repo: AdminRepo = deps_bot.resolve(AdminRepo)  # type: ignore[type-abstract]
        result = await admin_repo.get_by_id(UserId(str(telegram_user_id)))
        if not isinstance(result, Ok):
            return False
        admin = result.unwrap()
        return admin.is_active and admin.role in _ALLOWED_ROLES
    except (KeyError, TelegramAPIError, TelegramBadRequest, TelegramNetworkError):
        logger.exception("Admin role check failed for user_id=%s", telegram_user_id)
        return False


def validate_text(text: str, max_length: int = 255) -> bool:
    text = text.strip()
    return MIN_TEXT_LENGTH <= len(text) <= max_length


def format_file_size(size_mb: float) -> str:
    if size_mb >= 1024:
        return f"{size_mb / 1024:.2f} GB"
    return f"{size_mb:.2f} MB"


def generate_hashtags(category_name: str) -> str:
    clean = re.sub(r"[^\w\s\u0600-\u06FF]", "", category_name).strip()
    clean = re.sub(r"^(قسم\s+)", "", clean).strip()
    words = re.split(r"\s+و\s+|\s+و|\s+", clean)
    tags = [f"#{w.strip()}" for w in words if len(w.strip()) > 1]
    return " ".join(tags) if tags else "#كتب"


async def _upload_to_r2(
    message: Message,
    file_id: str,
    file_name: str,
) -> str | None:
    """Download file from Telegram and upload to R2, returning the R2 URL.

    Returns None if any step fails (non-fatal — book is still saved with
    Telegram file_id as fallback).
    """
    try:
        deps_bot = cast(DepsBot, message.bot)
        file_storage: FileStoragePort = deps_bot.resolve(FileStoragePort)  # type: ignore[type-abstract]
    except (KeyError, Exception) as exc:
        logger.warning("[AdminUpload] FileStoragePort not available: %s", exc)
        return None

    try:
        telegram_file = await message.bot.get_file(file_id)  # type: ignore[union-attr]
        file_bytes = await message.bot.download_file(telegram_file.file_path)  # type: ignore[union-attr]
        content = file_bytes.read() if hasattr(file_bytes, "read") else file_bytes  # type: ignore[union-attr]
    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as exc:
        logger.warning("[AdminUpload] Failed to download from Telegram: %s", exc)
        return None

    ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else "pdf"
    result = await file_storage.save_file(content, ext)
    if result.is_ok():
        url = result.unwrap()
        logger.info("[AdminUpload] Uploaded to R2: %s", url)
        return url
    else:
        logger.warning("[AdminUpload] R2 upload failed: %s", result.unwrap_err())
        return None


@router.message(F.document)
async def auto_detect_admin_upload(
    message: Message,
    state: FSMContext,
) -> None:
    if message.from_user is None or not await _is_admin(message.bot, message.from_user.id):
        return

    doc = message.document
    if not doc:
        return

    file_name = (doc.file_name or "").lower()
    if not file_name.endswith(ALLOWED_EXTENSIONS):
        await message.answer("⚠️ يا بابا، الصيغ المسموحة للرفع فقط هي:\nPDF / EPUB / MOBI")
        return

    file_size_mb = (doc.file_size or 0) / 1_000_000
    file_ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else "pdf"

    await state.update_data(
        file_id=doc.file_id,
        file_unique_id=doc.file_unique_id,
        file_size_mb=file_size_mb,
        file_ext=file_ext,
    )

    await state.set_state(AdminUploadStates.waiting_for_title)

    await message.reply(
        "📥 <b>تم كشف مرفق كتاب! تم بدء معالج الرفع اليدوي بنجاح.</b>\n\nمن فضلك أرسل الآن <b>اسم الكتاب الفعلي</b> 👇",
        parse_mode="HTML",
    )


@router.message(AdminUploadStates.waiting_for_title, F.text)
async def process_title(
    message: Message,
    state: FSMContext,
) -> None:
    if message.from_user is None or not await _is_admin(message.bot, message.from_user.id):
        await state.clear()
        return
    if not message.text:
        await message.answer("⚠️ أرسل اسم الكتاب كنص.")
        return
    title = message.text.strip()
    if not validate_text(title):
        await message.answer("⚠️ اسم الكتاب غير صالح.")
        return

    await state.update_data(book_title=title)
    await state.set_state(AdminUploadStates.waiting_for_author)
    await message.answer("✍️ ممتاز! أرسل الآن <b>اسم المؤلف</b>:")


@router.message(AdminUploadStates.waiting_for_author, F.text)
async def process_author(
    message: Message,
    state: FSMContext,
) -> None:
    if message.from_user is None or not await _is_admin(message.bot, message.from_user.id):
        await state.clear()
        return
    if not message.text:
        await message.answer("⚠️ أرسل اسم المؤلف كنص.")
        return
    author = message.text.strip()
    if not validate_text(author):
        await message.answer("⚠️ اسم المؤلف غير صالح.")
        return

    await state.update_data(book_author=author)
    await state.set_state(AdminUploadStates.waiting_for_description)
    await message.answer("📖 رائع، اكتب الآن <b>نبذة مختصرة ومميزة</b> عن هذا الكتاب:")


@router.message(AdminUploadStates.waiting_for_description, F.text)
async def process_description(
    message: Message,
    state: FSMContext,
) -> None:
    if message.from_user is None or not await _is_admin(message.bot, message.from_user.id):
        await state.clear()
        return
    if not message.text:
        await message.answer("⚠️ أرسل وصف الكتاب كنص.")
        return
    description = message.text.strip()
    if not validate_text(description, MAX_DESCRIPTION_LENGTH):
        await message.answer("⚠️ الوصف غير صالح أو طويل جداً.")
        return

    await state.update_data(book_description=description)

    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="تخطي ➡️", callback_data="skip_year")]])

    await state.set_state(AdminUploadStates.waiting_for_year)
    await message.answer("📅 أرسل <b>سنة الإصدار</b> كأرقام فقط، أو اضغط على <b>تخطي</b>:", reply_markup=kb)


@router.message(AdminUploadStates.waiting_for_year, F.text)
async def process_year(
    message: Message,
    state: FSMContext,
) -> None:
    if message.from_user is None or not await _is_admin(message.bot, message.from_user.id):
        await state.clear()
        return
    if not message.text:
        await message.answer("⚠️ سنة غير صحيحة.")
        return
    try:
        year = int(message.text.strip())
        current_year = datetime.now().year
        if not 1000 <= year <= current_year:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ سنة غير صحيحة.")
        return

    await state.update_data(book_year=year)
    await show_main_categories(message, state)


@router.callback_query(F.data == "skip_year", AdminUploadStates.waiting_for_year)
async def skip_year(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    if callback.from_user is None or not await _is_admin(callback.bot, callback.from_user.id):
        await state.clear()
        return
    await state.update_data(book_year=None)
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=None)
        await show_main_categories(callback.message, state)
    await callback.answer()


async def show_main_categories(message: Message, state: FSMContext, edit: bool = False) -> None:
    try:
        deps_bot = cast(DepsBot, message.bot)
        category_repo = deps_bot.resolve(CategoryRepo)  # type: ignore[type-abstract]

        all_res = await category_repo.get_all()
        if isinstance(all_res, Err):
            await message.answer("❌ فشل في تحميل الأقسام من السيرفر.")
            return

        all_categories = all_res.unwrap()
        main_categories = [c for c in all_categories if c.parent_id is None]

        if not main_categories:
            await message.answer("⚠️ لا توجد أقسام رئيسية مضافة في قاعدة البيانات.")
            return

        rows_btn = []
        for i in range(0, len(main_categories), 2):
            row = [InlineKeyboardButton(text=main_categories[i].name, callback_data=f"maincat_{main_categories[i].id}")]
            if i + 1 < len(main_categories):
                row.append(
                    InlineKeyboardButton(
                        text=main_categories[i + 1].name, callback_data=f"maincat_{main_categories[i + 1].id}"
                    )
                )
            rows_btn.append(row)

        kb = InlineKeyboardMarkup(inline_keyboard=rows_btn)
        await state.set_state(AdminUploadStates.waiting_for_main_category)

        if edit:
            await message.edit_text("🗂️ اختر القسم الرئيسي للكتاب:", reply_markup=kb)
        else:
            await message.answer("🗂️ اختر القسم الرئيسي للكتاب:", reply_markup=kb)

    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as e:
        logger.exception("Error showing main categories: %s", e)
        await message.answer("❌ حدث خطأ أثناء تحميل الأقسام الرئيسية.")


@router.callback_query(F.data.startswith("maincat_"), AdminUploadStates.waiting_for_main_category)
async def process_main_category(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    if callback.from_user is None or not await _is_admin(callback.bot, callback.from_user.id):
        await state.clear()
        return
    if not callback.data:
        await callback.answer("⚠️ خطأ في البيانات.", show_alert=True)
        return
    main_category_id = int(callback.data.split("_")[1])

    try:
        deps_bot = cast(DepsBot, callback.bot)
        category_repo = deps_bot.resolve(CategoryRepo)  # type: ignore[type-abstract]

        all_res = await category_repo.get_all()
        if isinstance(all_res, Err):
            await callback.answer("❌ خطأ أثناء جلب الأقسام من السيرفر.", show_alert=True)
            return

        all_categories = all_res.unwrap()
        subcategories = [c for c in all_categories if c.parent_id == main_category_id]

        if not subcategories:
            await callback.answer("⚠️ لا توجد أقسام فرعية مضافة لهذا القسم حالياً.", show_alert=True)
            return

        rows_btn = []
        for i in range(0, len(subcategories), 2):
            row = [InlineKeyboardButton(text=subcategories[i].name, callback_data=f"subcat_{subcategories[i].id}")]
            if i + 1 < len(subcategories):
                row.append(
                    InlineKeyboardButton(
                        text=subcategories[i + 1].name, callback_data=f"subcat_{subcategories[i + 1].id}"
                    )
                )
            rows_btn.append(row)

        rows_btn.append([InlineKeyboardButton(text="🔙 العودة للأقسام الرئيسية", callback_data="back_to_main_cats")])

        kb = InlineKeyboardMarkup(inline_keyboard=rows_btn)
        await state.set_state(AdminUploadStates.waiting_for_subcategory)

        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                "📌 ممتاز! الآن اختر <b>القسم الفرعي</b> المناسب والدقيق:", reply_markup=kb, parse_mode="HTML"
            )

        await callback.answer()

    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as e:
        logger.exception("Error showing subcategories: %s", e)
        await callback.answer("❌ حدث خطأ أثناء جلب الأقسام الفرعية.", show_alert=True)


@router.callback_query(F.data == "back_to_main_cats", AdminUploadStates.waiting_for_subcategory)
async def back_to_main_categories_handler(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    if callback.from_user is None or not await _is_admin(callback.bot, callback.from_user.id):
        await state.clear()
        return
    if isinstance(callback.message, Message):
        await show_main_categories(callback.message, state, edit=True)
    await callback.answer()


@router.callback_query(F.data.startswith("subcat_"), AdminUploadStates.waiting_for_subcategory)
async def process_subcategory(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    if callback.from_user is None or not await _is_admin(callback.bot, callback.from_user.id):
        await state.clear()
        return
    if not callback.data:
        await callback.answer("⚠️ خطأ في البيانات.", show_alert=True)
        return
    subcategory_id = int(callback.data.split("_")[1])
    data = await state.get_data()
    await state.clear()

    try:
        deps_bot = cast(DepsBot, callback.bot)
        category_repo = deps_bot.resolve(CategoryRepo)  # type: ignore[type-abstract]

        factory = get_async_session_factory()
        async with factory() as session:
            existing_id = await session.scalar(
                text("SELECT id FROM books WHERE file_unique_id = :fid"), {"fid": data["file_unique_id"]}
            )
            if existing_id:
                await callback.answer("⚠️ هذا الملف مضاف مسبقاً في قاعدة البيانات.", show_alert=True)
                return

            all_res = await category_repo.get_all()
            all_categories = all_res.unwrap() if isinstance(all_res, Ok) else []
            subcategory = next((c for c in all_categories if c.id == subcategory_id), None)
            hashtag = generate_hashtags(subcategory.name) if subcategory else "#كتب"

            calculated_hash = generate_book_hash(
                title=data["book_title"],
                author=data["book_author"],
            )

            file_size_bytes = round(data["file_size_mb"] * 1_000_000, 2)

            # Upload to R2 for universal access (single cloud storage location)
            ext = data.get("file_ext") or "pdf"
            file_name = f"{data['book_title']}.{ext}"
            r2_url = None
            if isinstance(callback.message, Message):
                r2_url = await _upload_to_r2(callback.message, data["file_id"], file_name)

            saved_id = await session.scalar(
                text("""
                    INSERT INTO books (
                        title, author, description, category_id,
                        file_url, file_id, file_unique_id, file_size, tags,
                        book_hash, pub_year, added_date, views, downloads
                    )
                    VALUES (:title, :author, :desc, :cat_id, :file_url,
                            :file_id, :fuid, :fsize, :tags, :hash, :year,
                            CURRENT_TIMESTAMP, 0, 0)
                    RETURNING id
                """),
                {
                    "title": data["book_title"],
                    "author": data["book_author"],
                    "desc": data["book_description"],
                    "cat_id": subcategory_id,
                    "file_url": r2_url,
                    "file_id": data["file_id"],
                    "fuid": data["file_unique_id"],
                    "fsize": file_size_bytes,
                    "tags": hashtag,
                    "hash": calculated_hash,
                    "year": data.get("book_year"),
                },
            )

    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as e:
        logger.exception("Database Save Error: %s", e)
        await callback.answer("❌ حدث خطأ داخلي أثناء حفظ بيانات الكتاب.", show_alert=True)
        return

    size_text = format_file_size(data["file_size_mb"])
    year_line = f"\n📅 <b>سنة الإصدار:</b> {data['book_year']}" if data.get("book_year") else ""

    caption = (
        f"📘 <b>الكتاب:</b> {data['book_title']}\n"
        f"✍️ <b>المؤلف:</b> {data['book_author']}\n"
        f"📖 <b>نبذة مختصرة:</b> {data['book_description']}\n"
        f"🗂️ <b>القسم:</b> {hashtag}{year_line}\n"
        f"📏 <b>حجم الملف:</b> [{size_text}]\n\n"
        f"📥 <b>اضغط على الملف أدناه للتحميل 👇</b>"
    )

    details_kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="📖 معلومات الكتاب", callback_data=f"book_{saved_id}")]]
    )

    if isinstance(callback.message, Message):
        await callback.message.delete()
        await callback.message.answer(
            "🎉 <b>تم حفظ الكتاب وتوفيره داخل المكتبة بنجاح! كارت العرض:</b>", parse_mode="HTML"
        )
        await callback.message.answer_document(
            document=data["file_id"], caption=caption, parse_mode="HTML", reply_markup=details_kb
        )

    await callback.answer()


@router.callback_query(F.data.startswith("book_"))
async def show_book_details(
    callback: CallbackQuery,
) -> None:
    if not callback.data:
        await callback.answer("⚠️ خطأ في البيانات.", show_alert=True)
        return
    book_id = int(callback.data.split("_")[1])

    try:
        factory = get_async_session_factory()
        async with factory() as session:
            row = (
                await session.execute(
                    text("SELECT title, author, description, pub_year, file_size FROM books WHERE id = :id"),
                    {"id": book_id},
                )
            ).one_or_none()

        if not row:
            await callback.answer("❌ عذراً، لم نتمكن من العثور على بيانات هذا الكتاب.", show_alert=True)
            return

        size_mb = float(row.file_size or 0) / 1_000_000
        size_text = format_file_size(size_mb)
        year_text = str(row.pub_year) if row.pub_year else "غير معروف"

        detail_text = (
            f"📘 <b>{row.title}</b>\n\n"
            f"✍️ <b>المؤلف:</b> {row.author}\n"
            f"📅 <b>سنة الإصدار:</b> {year_text}\n"
            f"📏 <b>الحجم:</b> {size_text}\n\n"
            f"📖 <b>الوصف:</b>\n{row.description}"
        )

        kb = InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="📥 تحميل الكتاب", callback_data=f"download_{book_id}")]]
        )

        if isinstance(callback.message, Message):
            await callback.message.answer(detail_text, parse_mode="HTML", reply_markup=kb)

    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as e:
        logger.error("Error showing details: %s", e)
        await callback.answer("❌ خطأ أثناء تحميل تفاصيل الكتاب.")
    await callback.answer()


@router.callback_query(F.data.startswith("download_"))
async def download_book(
    callback: CallbackQuery,
) -> None:
    if not callback.data:
        await callback.answer("⚠️ خطأ في البيانات.", show_alert=True)
        return
    book_id = int(callback.data.split("_")[1])

    try:
        factory = get_async_session_factory()
        async with factory() as session:
            row = (
                await session.execute(
                    text("SELECT file_url, file_id, title FROM books WHERE id = :id"),
                    {"id": book_id},
                )
            ).one_or_none()

        if not row:
            await callback.answer("❌ عذراً، الكتاب مفقود.", show_alert=True)
            return

        if isinstance(callback.message, Message):
            # Prefer R2 file_url (universal) over Telegram file_id (legacy)
            if row.file_url:
                await callback.message.answer(f"📥 تحميل كتاب: {row.title}\n\n🔗 {row.file_url}")
            elif row.file_id:
                await callback.message.answer_document(document=row.file_id, caption=f"📥 تحميل كتاب: {row.title}")
            else:
                await callback.answer("❌ لا يوجد ملف متاح للتحميل.", show_alert=True)

    except (TelegramBadRequest, TelegramNetworkError, TelegramAPIError) as e:
        logger.error("Error downloading book: %s", e)
        await callback.answer("❌ خطأ أثناء معالجة تحميل الملف.")
    await callback.answer()
