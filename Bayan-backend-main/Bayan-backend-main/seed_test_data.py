"""Seed test data for development / contract verification.

Idempotent — safe to run multiple times.  Reads DATABASE_URL from the
environment variable (or falls back to the app Settings singleton).
"""

from __future__ import annotations

import asyncio
import os
import sys

# Ensure the project root is on sys.path so imports resolve.
_PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from infrastructure.env_helpers import to_async_dsn


def _resolve_database_url() -> str:
    """Resolve the async database URL from env or Settings."""
    url = os.environ.get("DATABASE_URL", "").strip()
    if url:
        return to_async_dsn(url)
    try:
        from config.settings import get_settings

        return to_async_dsn(get_settings().DATABASE_URL)
    except Exception:
        print(
            "ERROR: DATABASE_URL is not set and could not be resolved from "
            "Settings.  Export DATABASE_URL or create a .env file.",
            file=sys.stderr,
        )
        sys.exit(1)


async def main() -> None:
    db_url = _resolve_database_url()
    print(f"[seed] Using DATABASE_URL={db_url.split('@')[-1] if '@' in db_url else db_url}")

    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from infrastructure.database.book_models import BookModel, CategoryModel

    engine = create_async_engine(db_url, echo=False)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with factory() as session:
        # ── Categories (idempotent) ────────────────────────────────────────
        cats = [
            "علوم إسلامية",
            "رواية",
            "قصة قصيرة",
            "ديوان شعري",
            "فكر وفلسفة",
            "علم نفس",
            "علوم",
            "تاريخ",
            "جغرافيا",
            "سيرة",
            "أدب",
            "لغة",
            "تراجم",
            "موسوعات",
            "سلسلة",
            "مكتبة",
            "مخطوطة",
            "دورية",
            "بحث",
            "رسالة علمية",
            "مؤتمر",
            "ندوة",
            "محاضرة",
            "خطبة",
            "فتوى",
            "فتاوى",
            "أحكام",
            "أصول",
            "فقه",
            "أصول فقه",
            "تفسير",
            "علوم قرآن",
            "حديث",
            "عقيدة",
            "توحيد",
            "أديان",
        ]
        cat_ids: dict[str, int] = {}
        for name in cats:
            r = await session.execute(select(CategoryModel).where(CategoryModel.name == name))
            existing = r.scalar_one_or_none()
            if existing is not None:
                cat_ids[name] = existing.id
            else:
                new_cat = CategoryModel(name=name)
                session.add(new_cat)
                await session.flush()
                cat_ids[name] = new_cat.id
        print(f"[seed] Categories ready ({len(cats)} total).")

        # ── Sample books (idempotent — skip if title already exists) ──────
        sample_books: list[dict[str, object]] = [
            {
                "title": "صحيح البخاري",
                "author": "الإمام البخاري",
                "category": "حديث",
                "description": "أول الكتب الستة وأصحها إسناداً",
                "views": 1500,
                "downloads": 400,
            },
            {
                "title": "صحيح مسلم",
                "author": "الإمام مسلم بن الحجاج",
                "category": "حديث",
                "description": "من أصح كتب الحديث بعد صحيح البخاري",
                "views": 1200,
                "downloads": 300,
            },
            {
                "title": "تفسير القرآن العظيم",
                "author": "إسماعيل بن عمر بن كثير",
                "category": "تفسير",
                "description": "من أشهر كتب التفسير بالمأثور",
                "views": 980,
                "downloads": 250,
            },
            {
                "title": "الرياض الناظرة",
                "author": "محمد بن أبي بكر ابن قيم الجوزية",
                "category": "علوم إسلامية",
                "description": "في أسماء الله الحسنى وصفاته العلى",
                "views": 600,
                "downloads": 180,
            },
            {
                "title": "بداية المجتهد",
                "author": "محمد بن أحمد بن رشد",
                "category": "أصول فقه",
                "description": "في الفقه المقارن على المذاهب الأربعة",
                "views": 500,
                "downloads": 150,
            },
            {
                "title": "الأم",
                "author": "الإمام الشافعي",
                "category": "فقه",
                "description": "من أقدم كتب الفقه المكتوبة",
                "views": 450,
                "downloads": 120,
            },
            {
                "title": "الموطأ",
                "author": "الإمام مالك بن أنس",
                "category": "فقه",
                "description": "أول كتاب صُنِّف في الحديث والفقه معاً",
                "views": 400,
                "downloads": 100,
            },
            {
                "title": "سنن أبي داود",
                "author": "أبو داود سليمان بن الأشعث",
                "category": "حديث",
                "description": "من كتب الحديث الستة",
                "views": 700,
                "downloads": 200,
            },
            {
                "title": "سنن الترمذي",
                "author": "محمد بن عيسى الترمذي",
                "category": "حديث",
                "description": "من كتب الحديث الستة — الجامع الكبير",
                "views": 550,
                "downloads": 160,
            },
            {
                "title": "سنن النسائي",
                "author": "أحمد بن شعيب النسائي",
                "category": "حديث",
                "description": "من كتب الحديث الستة — أصح كتب الحديث بعد البخاري ومسلم",
                "views": 480,
                "downloads": 140,
            },
            {
                "title": "سنن ابن ماجه",
                "author": "محمد بن يزيد القزويني",
                "category": "حديث",
                "description": "من كتب الحديث الستة",
                "views": 420,
                "downloads": 130,
            },
            {
                "title": "مسند الإمام أحمد",
                "author": "أحمد بن محمد بن حنبل",
                "category": "حديث",
                "description": "أكبر كتب المسند وأوسعها",
                "views": 380,
                "downloads": 110,
            },
            {
                "title": "زاد المعاد في هدي خير العباد",
                "author": "محمد بن أبي بكر ابن قيم الجوزية",
                "category": "علوم إسلامية",
                "description": "في هدي النبي ﷺ في شؤونه كلها",
                "views": 650,
                "downloads": 190,
            },
            {
                "title": "إحياء علوم الدين",
                "author": "أبو حامد الغزالي",
                "category": "علوم إسلامية",
                "description": "من أعظم كتب الزهد والرقائق والأخلاق",
                "views": 800,
                "downloads": 230,
            },
            {
                "title": "القانون الطبي",
                "author": "ابن سينا",
                "category": "علوم",
                "description": "من أشهر كتب الطب في الحضارة الإسلامية",
                "views": 350,
                "downloads": 90,
            },
            {
                "title": "البيان والتبيين",
                "author": "جعفر بن حبيب",
                "category": "أدب",
                "description": "من كتب الأدب والنوادر",
                "views": 200,
                "downloads": 60,
            },
            {
                "title": "الكامل في اللغة والأدب",
                "author": "المبرد",
                "category": "لغة",
                "description": "من أعظم كتب اللغة العربية",
                "views": 280,
                "downloads": 80,
            },
            {
                "title": "لسان العرب",
                "author": "ابن منظور",
                "category": "لغة",
                "description": "أشهر معاجم اللغة العربية",
                "views": 320,
                "downloads": 95,
            },
            {
                "title": "العقد الفريد",
                "author": "ابن عبد ربه",
                "category": "أدب",
                "description": "من أعظم كتب الأدب في التاريخ",
                "views": 260,
                "downloads": 75,
            },
            {
                "title": "الأغاني",
                "author": "أبو الفرج الأصفهاني",
                "category": "أدب",
                "description": "كتاب ضخم في الشعر والأغاني",
                "views": 220,
                "downloads": 65,
            },
            {
                "title": "سير أعلام النبلاء",
                "author": "شمس الدين الذهبي",
                "category": "تراجم",
                "description": "من أكبر كتب السير والتراجم",
                "views": 450,
                "downloads": 130,
            },
            {
                "title": "البداية والنهاية",
                "author": "إسماعيل بن عمر بن كثير",
                "category": "تاريخ",
                "description": "كتاب في التاريخ من البداية إلى النهاية",
                "views": 500,
                "downloads": 140,
            },
            {
                "title": "تاريخ الطبري",
                "author": "محمد بن جرير الطبري",
                "category": "تاريخ",
                "description": "من أشهر كتب التاريخ الإسلامي",
                "views": 420,
                "downloads": 120,
            },
            {
                "title": "فتوح البلدان",
                "author": "أحمد بن يحيى البغدادي",
                "category": "تاريخ",
                "description": "في أخبار الفتوحات الإسلامية",
                "views": 250,
                "downloads": 70,
            },
        ]

        seeded_books = 0
        for book_data in sample_books:
            r = await session.execute(select(BookModel).where(BookModel.title == book_data["title"]))
            if r.scalar_one_or_none() is not None:
                continue

            cat_name = book_data["category"]
            cat_id = cat_ids.get(cat_name, 1)

            session.add(
                BookModel(
                    title=book_data["title"],  # type: ignore[arg-type]
                    author=book_data["author"],  # type: ignore[arg-type]
                    description=book_data["description"],  # type: ignore[arg-type]
                    category_id=cat_id,
                    tags=cat_name,
                    views=book_data["views"],  # type: ignore[arg-type]
                    downloads=book_data["downloads"],  # type: ignore[arg-type]
                    pub_year=2024,
                    access_type="open",
                    tenant_id="00000000000000000000000000000000",
                )
            )
            seeded_books += 1

        await session.commit()
        print(f"[seed] Seeded {seeded_books} new book(s) ({len(sample_books)} total in seed list).")
        print("[seed] Done.")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
