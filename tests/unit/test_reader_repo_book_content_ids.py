from __future__ import annotations

import sys
import types
from unittest.mock import AsyncMock, MagicMock

import pytest

try:
    import sqlalchemy
except ModuleNotFoundError:
    sa = types.ModuleType("sqlalchemy")
    sa.select = lambda *a, **k: None
    sa.delete = lambda *a, **k: None
    exc = types.ModuleType("sqlalchemy.exc")

    class SQLAlchemyError(Exception):
        pass

    exc.SQLAlchemyError = SQLAlchemyError
    ext = types.ModuleType("sqlalchemy.ext")
    asyncio_mod = types.ModuleType("sqlalchemy.ext.asyncio")
    asyncio_mod.AsyncSession = object
    asyncio_mod.async_sessionmaker = object
    dialects = types.ModuleType("sqlalchemy.dialects")
    pg = types.ModuleType("sqlalchemy.dialects.postgresql")
    pg.insert = lambda *a, **k: None
    sys.modules.setdefault("sqlalchemy", sa)
    sys.modules.setdefault("sqlalchemy.exc", exc)
    sys.modules.setdefault("sqlalchemy.ext", ext)
    sys.modules.setdefault("sqlalchemy.ext.asyncio", asyncio_mod)
    sys.modules.setdefault("sqlalchemy.dialects", dialects)
    sys.modules.setdefault("sqlalchemy.dialects.postgresql", pg)

from domain.entities.book_content import BookContent, Chapter, Paragraph
from infrastructure.adapters.sqlalchemy_reader_repo import SqlalchemyReaderRepo
from shared.errors import AppError


def _session_factory(session: AsyncMock):
    factory = MagicMock()
    ctx = AsyncMock()
    ctx.__aenter__.return_value = session
    ctx.__aexit__.return_value = None
    factory.return_value = ctx
    return factory


@pytest.mark.asyncio
async def test_get_book_content_converts_orm_int_id_to_domain_str() -> None:
    session = AsyncMock()
    model = MagicMock()
    model.book_id = 42
    model.paragraphs = [{"index": 0, "text": "hello", "page": 1}]
    model.total_paragraphs = 1
    model.chapters = [{"title": "Ch1", "start_index": 0}]
    model.extracted_at = None
    result = MagicMock()
    result.scalar_one_or_none.return_value = model
    session.execute.return_value = result

    repo = SqlalchemyReaderRepo(_session_factory(session))
    out = await repo.get_book_content(42)

    assert out.is_ok()
    content = out.unwrap()
    assert content is not None
    assert content.book_id == "42"
    assert content.paragraphs[0].text == "hello"
    assert content.chapters[0].title == "Ch1"


@pytest.mark.asyncio
async def test_upsert_book_content_converts_domain_str_id_to_int() -> None:
    session = AsyncMock()
    existing = None
    result = MagicMock()
    result.scalar_one_or_none.return_value = existing
    session.execute.return_value = result

    repo = SqlalchemyReaderRepo(_session_factory(session))
    content = BookContent(
        book_id="77",
        paragraphs=[Paragraph(index=0, text="body", page=1)],
        total_paragraphs=1,
        chapters=[Chapter(title="Intro", start_index=0)],
    )
    out = await repo.upsert_book_content(content)

    assert out.is_ok()
    added_model = session.add.call_args.args[0]
    assert added_model.book_id == 77
    assert added_model.total_paragraphs == 1
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_book_content_rejects_invalid_id() -> None:
    session = AsyncMock()
    repo = SqlalchemyReaderRepo(_session_factory(session))

    out = await repo.get_book_content("abc")  # type: ignore[arg-type]

    assert out.is_err()
    assert out.unwrap_err() == AppError.INVALID_ARGUMENT
    session.execute.assert_not_called()


@pytest.mark.asyncio
async def test_upsert_book_content_rejects_invalid_id() -> None:
    session = AsyncMock()
    repo = SqlalchemyReaderRepo(_session_factory(session))
    content = BookContent(book_id="not-an-int")

    out = await repo.upsert_book_content(content)

    assert out.is_err()
    assert out.unwrap_err() == AppError.INVALID_ARGUMENT
    session.execute.assert_not_called()
