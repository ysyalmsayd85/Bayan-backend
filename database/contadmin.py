"""Database Administration CLI Tool (SQLAlchemy).

database/contadmin.py
───────────────────
"""

import argparse
import asyncio
import contextlib
import os

from sqlalchemy import text

from infrastructure.database.engine import close_db_engine, get_async_session_factory, init_db_engine
from infrastructure.env_helpers import to_async_dsn


async def show_stats() -> None:
    """Display system-wide statistics."""
    factory = get_async_session_factory()
    async with factory() as session:
        books = await session.scalar(text("SELECT count(*) FROM books"))
        users = await session.scalar(text("SELECT count(*) FROM users_profiles"))
        categories = await session.scalar(text("SELECT count(*) FROM categories"))
        pending = await session.scalar(text("SELECT count(*) FROM daily_download_queue WHERE status = 'pending'"))
    print(f"Books: {books}, Users: {users}, Categories: {categories}, Pending: {pending}")


async def show_queue() -> None:
    """Display pending queue items."""
    factory = get_async_session_factory()
    async with factory() as session:
        records = await session.execute(
            text("SELECT id, book_id, added_date FROM daily_download_queue WHERE status = 'pending'")
        )
        rows = records.all()
        if not rows:
            print("Queue is empty.")
        else:
            for r in rows:
                date_str = r.added_date.strftime("%Y-%m-%d %H:%M") if r.added_date else "N/A"
                print(f"id={r.id} book_id={r.book_id} added={date_str}")


async def test_search(keyword: str) -> None:
    """Test the FTS search from the terminal."""
    factory = get_async_session_factory()
    async with factory() as session:
        query = text("""
            SELECT id, title, author
            FROM books
            WHERE search_vector @@ plainto_tsquery('arabic_ext', :kw)
            LIMIT 5
        """)
        records = await session.execute(query, {"kw": keyword})
        rows = records.all()
        if not rows:
            print("No results.")
        else:
            for r in rows:
                print(f"id={r.id} title={r.title} author={r.author or 'N/A'}")


async def main() -> None:
    parser = argparse.ArgumentParser(description="Admin CLI tool")
    parser.add_argument("command", choices=["stats", "queue", "search"])
    parser.add_argument("--q", type=str, default="", help="Search keyword (used with search)")
    parser.add_argument("--env", default="dev")

    args = parser.parse_args()

    db_url: str | None = os.getenv(f"DATABASE_URL_{args.env.upper()}") or os.getenv("DATABASE_URL")
    if not db_url:
        print("DATABASE_URL not set.")
        return

    try:
        init_db_engine(to_async_dsn(db_url))
    except (ConnectionError, TimeoutError) as e:
        print(f"DB connection failed: {e}")
        return

    try:
        if args.command == "stats":
            await show_stats()
        elif args.command == "queue":
            await show_queue()
        elif args.command == "search":
            if not args.q:
                print("Use --q <keyword> for search.")
            else:
                await test_search(args.q)
    finally:
        await close_db_engine()


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main())
