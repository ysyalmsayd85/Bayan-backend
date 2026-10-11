"""Create all ORM tables that may be missing."""

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Import ALL model modules so their tables are registered in Base.metadata
import infrastructure.database.api_key_models
import infrastructure.database.auth_models
import infrastructure.database.book_models
import infrastructure.database.chat_models
import infrastructure.database.compliance_models
import infrastructure.database.gamification_models
import infrastructure.database.ingestion_models
import infrastructure.database.notification_models
import infrastructure.database.orm_models
import infrastructure.database.reader_models
import infrastructure.database.review_models
import infrastructure.database.tenant_models  # noqa: F401
from infrastructure.database.engine import close_db_engine, get_async_engine, init_db_engine
from infrastructure.database.models import Base
from infrastructure.env_helpers import to_async_dsn


async def main():
    url = os.environ.get(
        "DATABASE_URL",
        "postgresql+asyncpg://postgres:postgres@localhost:5432/bayan",
    )
    init_db_engine(to_async_dsn(url))
    engine = get_async_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        print("All tables created successfully")

    await close_db_engine()


if __name__ == "__main__":
    asyncio.run(main())
