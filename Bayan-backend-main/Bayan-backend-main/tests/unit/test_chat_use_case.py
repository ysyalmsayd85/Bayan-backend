"""Tests for the chat use case."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock

import pytest

from application.use_cases.chat_use_case import ChatInput, ChatUseCase
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok

pytestmark = pytest.mark.asyncio


class TestChatUseCase:
    """Tests for ChatUseCase."""

    @pytest.fixture
    def use_case(self) -> ChatUseCase:
        """Fixture that returns a ChatUseCase with mocked dependencies."""
        book_repo = AsyncMock()
        cache = AsyncMock()
        llm = AsyncMock()
        return ChatUseCase(book_repo=book_repo, cache=cache, llm=llm)

    async def test_empty_message_returns_invalid_input(self, use_case: ChatUseCase) -> None:
        """An empty message should return INVALID_INPUT error."""
        result = await use_case(ChatInput(user_id=UserId("1"), message=""))
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INVALID_INPUT

    async def test_whitespace_message_returns_invalid_input(self, use_case: ChatUseCase) -> None:
        """A whitespace-only message should return INVALID_INPUT error."""
        result = await use_case(ChatInput(user_id=UserId("1"), message="   "))
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INVALID_INPUT

    async def test_casual_route_without_history(self, use_case: ChatUseCase) -> None:
        """A greeting should route to casual without loading history."""
        llm = use_case._llm
        llm.generate_chat_reply = AsyncMock(return_value=Ok("أهلاً بك!"))  # type: ignore[method-assign]

        result = await use_case(ChatInput(user_id=UserId("1"), message="مرحبا"))
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert "أهلاً" in output.reply
        assert output.route == "casual"

    async def test_search_route_detected(self, use_case: ChatUseCase) -> None:
        """A search request should route to search."""
        llm = use_case._llm
        llm.generate_chat_reply = AsyncMock(return_value=Ok("دور لي عليه"))  # type: ignore[method-assign]

        result = await use_case(ChatInput(user_id=UserId("1"), message="ابحث عن كتاب"))
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.route == "search"

    async def test_recommendation_route_detected(self, use_case: ChatUseCase) -> None:
        """A recommendation request should route to recommendation."""
        llm = use_case._llm
        llm.generate_chat_reply = AsyncMock(return_value=Ok("اقترح لك 3 كتب"))  # type: ignore[method-assign]

        result = await use_case(ChatInput(user_id=UserId("1"), message="اقترح كتب عن الفلسفة"))
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.route == "recommendation"

    async def test_complex_route_detected(self, use_case: ChatUseCase) -> None:
        """A complex explanation request should route to complex."""
        llm = use_case._llm
        llm.generate_chat_reply = AsyncMock(return_value=Ok("شرح مفصل"))  # type: ignore[method-assign]

        result = await use_case(ChatInput(user_id=UserId("1"), message="اشرح لي كيف يعمل بروتوكول TCP بالتفصيل"))
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.route == "complex"

    async def test_llm_failure_returns_error(self, use_case: ChatUseCase) -> None:
        """When the LLM fails, the error should be propagated."""
        llm = use_case._llm
        llm.generate_chat_reply = AsyncMock(return_value=Err(AppError.EXTERNAL_ERROR))  # type: ignore[method-assign]

        result = await use_case(ChatInput(user_id=UserId("1"), message="مرحبا"))
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.EXTERNAL_ERROR

    async def test_loads_history_from_cache(self, use_case: ChatUseCase) -> None:
        """Chat history should be loaded from cache when available."""
        cache = use_case._cache
        history = [{"role": "user", "content": "مرحبا"}, {"role": "assistant", "content": "أهلاً"}]
        cache.get = AsyncMock(return_value=Ok(json.dumps(history)))  # type: ignore[method-assign]

        llm = use_case._llm
        llm.generate_chat_reply = AsyncMock(return_value=Ok("كيف أقدر أساعدك؟"))  # type: ignore[method-assign]

        result = await use_case(ChatInput(user_id=UserId("1"), message="عندي سؤال"))
        assert isinstance(result, Ok)

        system_prompt = llm.generate_chat_reply.call_args[1]["system_prompt"]
        assert "بيان" in system_prompt

        chat_history = llm.generate_chat_reply.call_args[1]["chat_history"]
        assert len(chat_history) == 2

    async def test_corrupted_cache_starts_fresh(self, use_case: ChatUseCase) -> None:
        """Corrupted cache data should be ignored and start fresh."""
        cache = use_case._cache
        cache.get = AsyncMock(return_value=Ok("not valid json{{{"))  # type: ignore[method-assign]

        llm = use_case._llm
        llm.generate_chat_reply = AsyncMock(return_value=Ok("أهلاً"))  # type: ignore[method-assign]

        result = await use_case(ChatInput(user_id=UserId("1"), message="مرحبا"))
        assert isinstance(result, Ok)

        chat_history = llm.generate_chat_reply.call_args[1]["chat_history"]
        assert chat_history == []

    async def test_cache_miss_starts_fresh(self, use_case: ChatUseCase) -> None:
        """A cache miss should result in an empty history."""
        cache = use_case._cache
        cache.get = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        llm = use_case._llm
        llm.generate_chat_reply = AsyncMock(return_value=Ok("أهلاً"))  # type: ignore[method-assign]

        result = await use_case(ChatInput(user_id=UserId("1"), message="مرحبا"))
        assert isinstance(result, Ok)

        chat_history = llm.generate_chat_reply.call_args[1]["chat_history"]
        assert chat_history == []

    async def test_persists_history_after_reply(self, use_case: ChatUseCase) -> None:
        """History should be persisted to cache after a reply."""
        cache = use_case._cache
        cache.get = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        llm = use_case._llm
        llm.generate_chat_reply = AsyncMock(return_value=Ok("أهلاً بك!"))  # type: ignore[method-assign]

        result = await use_case(ChatInput(user_id=UserId("1"), message="مرحبا"))
        assert isinstance(result, Ok)

        set_call = cache.set.call_args  # type: ignore[attr-defined]
        assert set_call is not None
        key = set_call[0][0]
        assert "zamzam:chat:1" in key
        saved = json.loads(set_call[0][1])
        assert len(saved) == 2
        assert saved[0]["role"] == "user"
        assert saved[0]["content"] == "مرحبا"
        assert saved[1]["role"] == "assistant"

    async def test_cache_write_failure_does_not_crash(self, use_case: ChatUseCase) -> None:
        """A cache write failure should not crash the use case."""
        cache = use_case._cache
        cache.get = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]
        cache.set = AsyncMock(side_effect=RuntimeError("Redis down"))  # type: ignore[method-assign]

        llm = use_case._llm
        llm.generate_chat_reply = AsyncMock(return_value=Ok("أهلاً بك!"))  # type: ignore[method-assign]

        result = await use_case(ChatInput(user_id=UserId("1"), message="مرحبا"))
        assert isinstance(result, Ok)

    async def test_profile_injected_into_system_prompt(self, use_case: ChatUseCase) -> None:
        """The user profile should be injected into the system prompt."""
        llm = use_case._llm
        llm.generate_chat_reply = AsyncMock(return_value=Ok("تفضل"))  # type: ignore[method-assign]

        profile = {"preferred_style": "formal", "favorite_genre": "فلسفة"}
        result = await use_case(ChatInput(user_id=UserId("1"), message="أريد كتاباً", user_profile=profile))
        assert isinstance(result, Ok)

        system_prompt = llm.generate_chat_reply.call_args[1]["system_prompt"]
        assert "formal" in system_prompt or "فلسفة" in system_prompt

    async def test_history_summary_injected(self, use_case: ChatUseCase) -> None:
        """The history summary should be injected into the system prompt."""
        llm = use_case._llm
        llm.generate_chat_reply = AsyncMock(return_value=Ok("تفضل"))  # type: ignore[method-assign]

        result = await use_case(
            ChatInput(user_id=UserId("1"), message="أريد كتاباً", history_summary="قرأ روايات كثيرة")
        )
        assert isinstance(result, Ok)

        system_prompt = llm.generate_chat_reply.call_args[1]["system_prompt"]
        assert "قرأ" in system_prompt

    async def test_reply_cleans_robotic_phrases(self, use_case: ChatUseCase) -> None:
        """Robotic phrases like "يرجى" should be cleaned from replies."""
        llm = use_case._llm
        llm.generate_chat_reply = AsyncMock(return_value=Ok("يرجى الانتظار"))  # type: ignore[method-assign]

        result = await use_case(ChatInput(user_id=UserId("1"), message="مرحبا"))
        assert isinstance(result, Ok)
        assert "يرجى" not in result.unwrap().reply

    async def test_route_is_casual_for_chat_words(self, use_case: ChatUseCase) -> None:
        """Chat words should result in a casual route."""
        llm = use_case._llm
        llm.generate_chat_reply = AsyncMock(return_value=Ok("هلا فيك"))  # type: ignore[method-assign]

        result = await use_case(ChatInput(user_id=UserId("1"), message="كيفك"))
        assert isinstance(result, Ok)
        assert result.unwrap().route == "casual"
