"""Stage 2.5 — chat message reactions.

Repository-level tests against in-memory SQLite (no external services).
"""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import Column, String, Table
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from application.dto.chat_dto import ChatMessageDTO
from infrastructure.adapters.sqlalchemy_chat_repo import SqlalchemyChatRepo
from infrastructure.database.chat_models import (
    ChatMessageModel,
    ChatMessageReactionModel,
    ConversationModel,
)
from shared.ids import ConversationId, UserId

pytestmark = pytest.mark.asyncio


_META = ChatMessageModel.metadata


def _ensure_fk_targets() -> None:
    """Register FK-target stub tables absent from this metadata bundle."""
    for name in ("tenants", "user_accounts"):
        if name not in _META.tables:
            Table(name, _META, Column("id", String(36), primary_key=True))


@pytest.fixture
async def repo():
    _ensure_fk_targets()
    engine = create_async_engine("sqlite+aiosqlite://")
    # SQLite does not enforce FKs; only create the chat tables so real
    # Postgres-only JSONB models are never pulled in during a full-suite run.
    tables = [
        _META.tables[name]
        for name in ("conversations", "chat_messages", "chat_message_reactions")
        if name in _META.tables
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda sync_conn: _META.create_all(sync_conn, tables=tables, checkfirst=True))
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    yield SqlalchemyChatRepo(session_factory=factory)
    await engine.dispose()


async def _seed_message(repo: SqlalchemyChatRepo, user_id: UserId) -> ChatMessageDTO:
    msg_result = await repo.add_message(
        user_id=user_id,
        role="assistant",
        content="hello",
        conversation_id=ConversationId("conv-1"),
    )
    return msg_result.unwrap()


async def test_set_reaction_like(repo) -> None:
    user = UserId("user-1")
    msg = await _seed_message(repo, user)

    state = (await repo.set_reaction(user, msg.id, "like")).unwrap()
    assert state.reaction == "like"
    assert state.counts == {"like": 1}
    assert state.bookmarked is False


async def test_like_dislike_exclusive(repo) -> None:
    user = UserId("user-1")
    msg = await _seed_message(repo, user)

    await repo.set_reaction(user, msg.id, "like")
    state = await repo.get_reaction_state(user, msg.id)
    assert state.unwrap().reaction == "like"

    state = (await repo.set_reaction(user, msg.id, "dislike")).unwrap()
    assert state.reaction == "dislike"
    assert state.counts == {"dislike": 1}


async def test_bookmark(repo) -> None:
    user = UserId("user-1")
    msg = await _seed_message(repo, user)

    state = (await repo.set_reaction(user, msg.id, "bookmark")).unwrap()
    assert state.bookmarked is True
    assert state.reaction is None

    state = (await repo.delete_reaction(user, msg.id, "bookmark")).unwrap()
    assert state.bookmarked is False


async def test_delete_reaction(repo) -> None:
    user = UserId("user-1")
    msg = await _seed_message(repo, user)

    await repo.set_reaction(user, msg.id, "like")
    state = (await repo.delete_reaction(user, msg.id, "like")).unwrap()
    assert state.reaction is None
    assert state.counts == {}


async def test_get_reactions_for_messages(repo) -> None:
    user = UserId("user-1")
    msg_a = await _seed_message(repo, user)
    msg_b = await _seed_message(repo, user)

    await repo.set_reaction(user, msg_a.id, "like")
    await repo.set_reaction(user, msg_b.id, "bookmark")

    states = (await repo.get_reactions_for_messages(user, [msg_a.id, msg_b.id, "none"])).unwrap()
    assert states[msg_a.id].reaction == "like"
    assert states[msg_b.id].bookmarked is True
    assert states["none"].reaction is None


async def test_unknown_type_rejected(repo) -> None:
    user = UserId("user-1")
    msg = await _seed_message(repo, user)
    err = await repo.set_reaction(user, msg.id, "love")
    assert err.is_err()


async def test_reaction_on_foreign_message_fails(repo) -> None:
    user = UserId("user-1")
    msg = await _seed_message(repo, user)
    other = UserId("user-2")
    err = await repo.set_reaction(other, msg.id, "like")
    assert err.is_err()
