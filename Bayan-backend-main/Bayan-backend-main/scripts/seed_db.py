"""Seed the database with categories and test data."""

import asyncio
import os

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from infrastructure.database.models import Base
from infrastructure.env_helpers import to_async_dsn


async def run():
    # تعديل: جلب الرابط من متغيرات البيئة بدلاً من كتابته يدوياً
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise ValueError("DATABASE_URL environment variable is not set!")

    engine = create_async_engine(to_async_dsn(database_url))

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        print("Tables created")

        # Check categories
        result = await conn.execute(text("SELECT count(*) FROM categories"))
        count = result.scalar()
        if count == 0:
            default_tenant = "00000000000000000000000000000000"
            cats = [
                (1, "أدب وروايات عربية", None),
                (2, "تطوير الذات والنجاح", None),
                (3, "الدراسات الإسلامية", None),
                (4, "العلوم الطبيعية", None),
                (5, "التاريخ والجغرافيا", None),
                (6, "الاقتصاد والأعمال", None),
                (7, "الطب والصحة", None),
                (8, "الحاسوب والتقنية", None),
                (9, "اللغات والتعليم", None),
                (10, "روايات عالمية مترجمة", 1),
                (11, "أدب عربي", 1),
                (12, "خيال علمي وفانتازيا", 1),
                (13, "أدب بوليسي وجريمة", 1),
                (14, "قصص قصيرة", 1),
                (15, "بناء العادات والإنتاجية", 2),
                (16, "علم النفس والسلوك", 2),
                (17, "الذكاء العاطفي والعلاقات", 2),
                (18, "قصص النجاح والسير الذاتية", 2),
                (19, "القرآن الكريم وتفاسيره", 3),
                (20, "السيرة النبوية والتاريخ الإسلامي", 3),
                (21, "الحديث النبوي وعلومه", 3),
                (22, "الفقه والعقيدة", 3),
                (23, "الرقائق وتزكية النفس", 3),
                (24, "الفيزياء والفلك", 4),
                (25, "الكيمياء", 4),
                (26, "الرياضيات والإحصاء", 4),
                (27, "علوم الأرض والبيئة", 4),
                (28, "الأحياء والوراثة", 4),
                (29, "تاريخ العالم والحضارات", 5),
                (30, "التاريخ العربي والإسلامي", 5),
                (31, "الجغرافيا والخرائط", 5),
                (32, "أحداث غيرت مجرى التاريخ", 5),
                (33, "الوعي المالي والاستثمار", 6),
                (34, "ريادة الأعمال والمشاريع الناشئة", 6),
                (35, "الإدارة والقيادة", 6),
                (36, "التسويق والمبيعات", 6),
                (37, "الطب العام والأمراض", 7),
                (38, "الصحة النفسية", 7),
                (39, "التغذية واللياقة البدنية", 7),
                (40, "الإسعافات الأولية", 7),
                (41, "أمن المعلومات والشبكات", 8),
                (42, "البرمجة وهندسة البرمجيات", 8),
                (43, "الذكاء الاصطناعي وعلوم البيانات", 8),
                (44, "أنظمة التشغيل والصيانة", 8),
                (45, "اللغة الإنجليزية", 9),
                (46, "اللغات الأوروبية", 9),
                (47, "اللغات الآسيوية", 9),
                (48, "علوم اللغة العربية", 9),
            ]
            for cid, name, parent_id in cats:
                parent_str = f"'{parent_id}'" if parent_id else "NULL"
                await conn.execute(
                    text(
                        f"INSERT INTO categories (id, name, parent_id, tenant_id) "
                        f"VALUES ({cid}, '{name}', {parent_str}, '{default_tenant}') "
                        f"ON CONFLICT (id) DO NOTHING"
                    )
                )
            print("Categories seeded")
        else:
            print(f"Categories exist: {count}")

        # Check for books
        result = await conn.execute(text("SELECT count(*) FROM books"))
        count = result.scalar()
        if count == 0:
            default_tenant = "00000000000000000000000000000000"
            await conn.execute(
                text(f"""
                INSERT INTO books (id, title, author, description, tenant_id, category_id)
                VALUES (1, 'كتاب العربية', 'د. أحمد', 'كتاب تعليم اللغة العربية', '{default_tenant}', 9)
                ON CONFLICT (id) DO NOTHING
            """)
            )
            print("Test book seeded")
        else:
            print(f"Books exist: {count}")

    await engine.dispose()
    print("Done")


if __name__ == "__main__":
    asyncio.run(run())
