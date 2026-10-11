"""Seed load-test data: books + a login user.

Idempotent — safe to run repeatedly against a migrated database.  Used by the
k6 load-test harness (locally and in CI) so that auth, search, book-detail and
mixed-load scenarios exercise real data rather than hot empty tables.

Usage:
    DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/bayan_test \
        uv run python tests/load/seed_load_test_data.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import uuid

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import infrastructure.database.api_key_models
import infrastructure.database.auth_models
import infrastructure.database.billing_models
import infrastructure.database.book_models
import infrastructure.database.chat_models
import infrastructure.database.compliance_models
import infrastructure.database.gamification_models
import infrastructure.database.ingestion_models
import infrastructure.database.notification_models
import infrastructure.database.orm_models
import infrastructure.database.reader_models
import infrastructure.database.review_models
import infrastructure.database.tenant_models
from infrastructure.database.auth_models import UserAccountModel
from infrastructure.database.book_models import BookModel
from infrastructure.env_helpers import to_async_dsn

DEFAULT_TENANT_ID = "00000000000000000000000000000000"
TEST_EMAIL = "loadtest@example.com"
TEST_PASSWORD = "LoadTest123!"

# Subject matter matching the k6 keyword corpus so search scenarios return rows.
_KEYWORDS = [
    "javascript",
    "python",
    "machine learning",
    "history",
    "data structures",
    "algorithms",
    "physics",
    "chemistry",
    "literature",
    "philosophy",
    "economics",
    "biology",
    "calculus",
    "linear algebra",
    "statistics",
    "computer science",
    "engineering",
    "medicine",
    "art",
    "music",
]


def _books() -> list[dict]:
    books: list[dict] = []
    for i, kw in enumerate(_KEYWORDS, start=1):
        for edition in (1, 2):
            title = f"{kw.title()} — {edition}. {('A', 'B')[edition - 1]}"
            books.append(
                {
                    "title": title,
                    "author": f"Load Author {i}",
                    "description": f"Reference {kw} textbook used by the k6 load-test corpus.",
                    "category_id": (i % 10) + 1,
                    "tags": f"{kw}, load-test",
                    "views": i * 100,
                    "downloads": i * 10,
                    "pub_year": 2020 + (i % 5),
                    "access_type": "open",
                    "license_type": "open",
                    "license_url": "https://example.com/license/open",
                    "file_url": f"https://example.com/books/{i}.pdf",
                    "tenant_id": DEFAULT_TENANT_ID,
                }
            )
    return books


async def main() -> int:
    raw_url = os.environ.get("DATABASE_URL")
    if not raw_url:
        print("ERROR: DATABASE_URL is not set.", file=sys.stderr)
        return 2
    db_url = to_async_dsn(raw_url)

    engine = create_async_engine(db_url, echo=False)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    added_users = 0
    added_books = 0
    updated_books = 0

    async with factory() as session:
        user = await session.scalar(select(UserAccountModel).where(UserAccountModel.email == TEST_EMAIL))
        if user is None:
            from infrastructure.adapters.argon2_hasher import Argon2Hasher

            session.add(
                UserAccountModel(
                    id=str(uuid.uuid4()).replace("-", ""),
                    tenant_id=DEFAULT_TENANT_ID,
                    email=TEST_EMAIL,
                    email_verified=True,
                    status="active",
                    password_hash=Argon2Hasher().hash(TEST_PASSWORD),
                    display_name="Load Test User",
                )
            )
            added_users = 1

        for book_data in _books():
            book = await session.scalar(select(BookModel).where(BookModel.title == book_data["title"]))
            if book is None:
                session.add(BookModel(**book_data))
                added_books += 1
                continue
            if not book.file_url or not book.license_type:
                book.file_url = book_data["file_url"]
                book.license_type = book_data["license_type"]
                book.license_url = book_data["license_url"]
                updated_books += 1

        await session.commit()

    await engine.dispose()
    print(
        f"[load-seed] users+{added_users} books+{added_books} updated+{updated_books} "
        f"({len(_books())} in corpus; email={TEST_EMAIL})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
