"""Stage 2.6 — chat message soft-delete.

Repository + use-case level tests against in-memory SQLite.
"""

from __future__ import annotations

import pytest
from sqlalchemy import Column, String, Table
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from application.dto.chat_dto import DeleteChatMessageInput
from application.use_cases.chat.delete_chat_message_uc import DeleteChatMessageUseCase
from infrastructure.adapters.sqlalchemy_chat_repo import SqlalchemyChatRepo
from infrastructure.database.chat_models import (
    ChatMessageModel,
    ChatMessageReactionModel,
    ConversationModel,
)
from shared.errors import AppError
from shared.ids import ConversationId, UserId

pytestmark = pytest.mark.asyncio

_META = ChatMessageModel.metadata


def _ensure_fk_targets() -> None:
    for name in ("tenants", "user_accounts"):
        if name not in _META.tables:
            Table(name, _META, Column("id", String(36), primary_key=True))


@pytest.fixture
async def repo():
    _ensure_fk_targets()
    engine = create_async_engine("sqlite+aiosqlite://")
    # SQLite does not enforce FKs; only create the chat tables so real
    # Postgres-only JSONB models are never pulled in during a full-suite run.
    tables = [_META.tables[name] for name in ("conversations", "chat_messages") if name in _META.tables]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: _META.create_all(c, tables=tables, checkfirst=True))
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    yield SqlalchemyChatRepo(session_factory=factory)
    await engine.dispose()


async def _add_user_message(repo: SqlalchemyChatRepo, user_id: UserId):
    return (
        await repo.add_message(
            user_id=user_id,
            role="user",
            content="hello",
            conversation_id=ConversationId("conv-1"),
        )
    ).unwrap()


async def test_delete_hides_from_history_and_nulls_content(repo) -> None:
    user = UserId("user-1")
    msg = await _add_user_message(repo, user)
    # companion assistant reply
    (await repo.add_message(user, "assistant", "reply", ConversationId("conv-1"))).unwrap()

    deleted = (await repo.delete_message(msg.id, user)).unwrap()
    assert deleted == 1

    history = (await repo.get_history(user, conversation_id=ConversationId("conv-1"))).unwrap()
    assert all(m.id != msg.id for m in history)

    by_id = (await repo.get_by_id(msg.id, user)).unwrap()
    assert by_id is None


async def test_delete_requires_ownership(repo) -> None:
    owner = UserId("owner")
    other = UserId("other")
    msg = await _add_user_message(repo, owner)

    deleted = (await repo.delete_message(msg.id, other)).unwrap()
    assert deleted == 0

    uc = DeleteChatMessageUseCase(repo)
    result = await uc(DeleteChatMessageInput(user_id=other, message_id=msg.id))
    assert result.is_err()
    assert result.unwrap_err() is AppError.NOT_FOUND


async def test_count_excludes_deleted(repo) -> None:
    user = UserId("user-1")
    msg = await _add_user_message(repo, user)
    (await repo.add_message(user, "assistant", "reply", ConversationId("conv-1"))).unwrap()

    assert (await repo.count_by_user(user, conversation_id=ConversationId("conv-1"))).unwrap() == 2
    await repo.delete_message(msg.id, user)
    assert (await repo.count_by_user(user, conversation_id=ConversationId("conv-1"))).unwrap() == 1


async def test_use_case_ok(repo) -> None:
    user = UserId("user-1")
    msg = await _add_user_message(repo, user)
    uc = DeleteChatMessageUseCase(repo)
    result = await uc(DeleteChatMessageInput(user_id=user, message_id=msg.id))
    assert result.is_ok()
    assert result.unwrap().deleted_count == 1
