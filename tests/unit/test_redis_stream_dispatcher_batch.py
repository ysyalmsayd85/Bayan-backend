"""L-21 regression: _write_to_postgres must batch its existence check (no N+1)."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from sqlalchemy import tuple_

from infrastructure.adapters.redis_stream_dispatcher import (
    NotificationIntent,
    RedisStreamNotificationDispatcher,
)
from shared.result import Ok


def _intent(user_id: str, book_id: str) -> NotificationIntent:
    return NotificationIntent(
        user_id=user_id,
        book_id=book_id,
        title="test",
        author="author",
        file_url=None,
        legacy_file_id=None,
        requested_lang="ar",
        found_lang="ar",
        tenant_id=None,
        notification_type="book_available",
    )


class FakeOutboxRow:
    def __init__(self, user_id: int, book_id: int) -> None:
        self.user_id = user_id
        self.book_id = book_id


class FakeOutboxModel:
    """Stand-in for NotificationOutboxModel with the attributes the dispatcher uses."""

    user_id: int = 0
    book_id: int = 0
    status: str = ""
    title: str = ""
    author: str = ""
    file_url: Any = None
    legacy_file_id: Any = None
    requested_lang: str = "ar"
    found_lang: str = "ar"
    tenant_id: str = ""

    def __init__(self, **kwargs: Any) -> None:
        for key, value in kwargs.items():
            setattr(self, key, value)


async def _write(adapter, intents):
    return await adapter._write_to_postgres(intents)


def _run(adapter: RedisStreamNotificationDispatcher, intents: list[NotificationIntent]) -> Any:
    return asyncio.run(_write(adapter, intents))


def _build_adapter(session: AsyncMock) -> RedisStreamNotificationDispatcher:
    factory = MagicMock()
    cm = MagicMock()
    cm.__aenter__.return_value = session
    cm.__aexit__ = AsyncMock(return_value=False)
    factory.return_value = cm
    return RedisStreamNotificationDispatcher(redis=AsyncMock(), session_factory=factory)


def test_batched_existence_check_single_query() -> None:
    session = AsyncMock()
    # One already-pending pair exists for ("1", "2"); ("3","4") is brand new.
    session.execute.return_value = MagicMock(all=lambda: [FakeOutboxRow(user_id=1, book_id=2)])
    adapter = _build_adapter(session)

    with patch(
        "infrastructure.database.orm_models.NotificationOutboxModel",
        FakeOutboxModel,
    ):
        result = _run(adapter, [_intent("1", "2"), _intent("3", "4")])

    assert isinstance(result, Ok)
    assert result.value == 1
    # Exactly one SELECT (the batched existence check) + the commit.
    select_stmts = [c.args[0] for c in session.execute.await_args_list]
    assert len(select_stmts) == 1
    # The sole existence query must compare (user_id, book_id) tuples in one shot.
    stmt = select_stmts[0]
    from sqlalchemy.sql.elements import Tuple

    tuple_in_criteria = any(
        type(c).__name__ == "BinaryExpression" and isinstance(c.left, Tuple) and len(c.left.clauses) == 2
        for c in stmt._where_criteria
    )
    assert tuple_in_criteria, "expected a (user_id, book_id) IN (...) filter"
    # Only the new pair is inserted.
    assert session.add.call_count == 1
    assert session.commit.await_count == 1
    assert session.add.call_args.args[0].book_id == 4


def test_no_intents_means_no_queries() -> None:
    session = AsyncMock()
    adapter = _build_adapter(session)
    with patch(
        "infrastructure.database.orm_models.NotificationOutboxModel",
        FakeOutboxModel,
    ):
        result = _run(adapter, [])
    assert isinstance(result, Ok)
    assert result.value == 0
    session.execute.assert_not_called()
    # No rows were added, but the adapter still commits at the end (harmless).


def test_non_numeric_ids_skipped_without_query() -> None:
    session = AsyncMock()
    session.execute.return_value = MagicMock(all=lambda: [])
    adapter = _build_adapter(session)
    with patch(
        "infrastructure.database.orm_models.NotificationOutboxModel",
        FakeOutboxModel,
    ):
        result = _run(adapter, [_intent("abc", "4"), _intent("1", "xyz")])
    assert isinstance(result, Ok)
    assert result.value == 0
    session.execute.assert_not_called()
    session.add.assert_not_called()


def _collect_tuples(stmt: Any) -> list[Any]:
    found: list[Any] = []
    for c in getattr(stmt, "_where_criteria", []) or []:
        for elem in getattr(c, "clauses", []) or [c]:
            if isinstance(elem, tuple_):
                found.append(elem)
    return found
