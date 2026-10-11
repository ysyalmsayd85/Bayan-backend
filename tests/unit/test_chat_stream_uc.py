"""Tests for SendChatMessageStreamUseCase — SSE correctness (R24)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from application.dto.chat_dto import SendChatMessageInput
from application.use_cases.chat.send_chat_message_stream_uc import (
    SendChatMessageStreamUseCase,
)
from shared.ids import ConversationId, UserId
from shared.result import Ok

pytestmark = pytest.mark.asyncio

_USER = UserId("u-1")
_CONV = ConversationId("conv-1")


async def _tokens(*items: str, gap: float = 0.0):
    for item in items:
        yield item
        if gap:
            await asyncio.sleep(gap)


async def _hang_after(first: str):
    yield first
    await asyncio.Event().wait()  # never completes


def _build(
    *,
    heartbeat: float = 15.0,
    read_timeout: float = 60.0,
    flush_interval: float = 1.0,
    llm=None,
) -> tuple[SendChatMessageStreamUseCase, AsyncMock]:
    chat_repo = AsyncMock()
    chat_repo.add_message.return_value = Ok(SimpleNamespace(id="msg-1"))
    chat_repo.update_assistant_message.return_value = Ok(SimpleNamespace(id="msg-1"))
    chat_repo.enforce_retention.return_value = Ok(None)

    chat_use_case = AsyncMock()
    chat_use_case.build_prompts.return_value = ("sys", "user", "casual")

    uc = SendChatMessageStreamUseCase(
        chat_use_case=chat_use_case,
        chat_repo=chat_repo,
        conversation_repo=AsyncMock(),
        llm=llm,
        heartbeat_interval=heartbeat,
        read_timeout=read_timeout,
        flush_interval=flush_interval,
    )
    return uc, chat_repo


def _input() -> SendChatMessageInput:
    return SendChatMessageInput(user_id=_USER, conversation_id=_CONV, message="hello")


async def _collect(uc: SendChatMessageStreamUseCase) -> list[str]:
    return [event async for event in uc.stream(_input())]


async def test_streams_tokens_and_persists_final_reply() -> None:
    llm = SimpleNamespace(generate_chat_reply_stream=lambda **_: _tokens("Hel", "lo"))

    uc, chat_repo = _build(llm=llm, flush_interval=100.0)
    events = await _collect(uc)

    assert any('"type": "token"' in e and '"content": "Hel"' in e for e in events)
    assert any('"type": "token"' in e and '"content": "lo"' in e for e in events)
    assert any('"type": "done"' in e for e in events)

    roles = [call.kwargs["role"] for call in chat_repo.add_message.await_args_list]
    assert roles == ["user", "assistant"]
    assistant_calls = [c for c in chat_repo.add_message.await_args_list if c.kwargs["role"] == "assistant"]
    assert assistant_calls[0].kwargs["content"] == "Hello"


async def test_heartbeat_is_emitted_while_model_is_quiet() -> None:
    llm = SimpleNamespace(generate_chat_reply_stream=lambda **_: _tokens("A", "B", gap=0.03))

    uc, _ = _build(llm=llm, heartbeat=0.01, read_timeout=5.0, flush_interval=100.0)
    events = await _collect(uc)

    assert any(e == ": ping\n\n" for e in events)


async def test_hard_read_timeout_yields_error_and_persists_partial() -> None:
    llm = SimpleNamespace(generate_chat_reply_stream=lambda **_: _hang_after("Partial"))

    uc, chat_repo = _build(llm=llm, heartbeat=0.01, read_timeout=0.05, flush_interval=100.0)
    events = await _collect(uc)

    assert any('"type": "error"' in e for e in events)
    assert any('"type": "done"' in e for e in events)
    assistant_calls = [c for c in chat_repo.add_message.await_args_list if c.kwargs["role"] == "assistant"]
    assert assistant_calls
    assert assistant_calls[-1].kwargs["content"] == "Partial"


async def test_dropped_connection_persists_partial_reply() -> None:
    llm = SimpleNamespace(generate_chat_reply_stream=lambda **_: _tokens("Hel", "lo", gap=0.05))

    uc, chat_repo = _build(llm=llm, flush_interval=100.0)
    agen = uc.stream(_input())
    try:
        async for event in agen:
            if '"type": "token"' in event:
                break
    finally:
        await agen.aclose()

    assistant_calls = [c for c in chat_repo.add_message.await_args_list if c.kwargs["role"] == "assistant"]
    assert assistant_calls
    assert assistant_calls[-1].kwargs["content"] == "Hel"


async def test_incremental_flush_updates_assistant_message() -> None:
    llm = SimpleNamespace(generate_chat_reply_stream=lambda **_: _tokens("A", "B", "C", gap=0.02))

    uc, chat_repo = _build(llm=llm, heartbeat=0.005, flush_interval=0.015)
    await _collect(uc)

    assert chat_repo.update_assistant_message.await_count >= 1
