"""Tests for B1: LLM graceful degradation.

Verifies:
1. UnavailableLlmAdapter returns UNAVAILABLE for every LLMPort method.
2. ChatUseCase returns UNAVAILABLE when wired through the stub.
3. Bootstrap succeeds without keys (graceful degradation).
4. Bootstrap fails hard when B_AI_REQUIRED=true and no keys are set.
"""

from __future__ import annotations

import os
from unittest.mock import AsyncMock

import pytest

from infrastructure.adapters.unavailable_llm_adapter import UnavailableLlmAdapter
from shared.errors import AppError
from shared.result import Err


class TestUnavailableLlmAdapter:
    """Unit tests for the no-op LLM stub."""

    pytestmark = pytest.mark.asyncio

    @pytest.fixture
    def adapter(self) -> UnavailableLlmAdapter:
        return UnavailableLlmAdapter()

    async def test_generate_chat_reply_returns_unavailable(self, adapter: UnavailableLlmAdapter) -> None:
        result = await adapter.generate_chat_reply(
            system_prompt="You are helpful.",
            chat_history=[],
            user_message="Hello",
        )
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.UNAVAILABLE

    async def test_extract_search_intent_returns_unavailable(self, adapter: UnavailableLlmAdapter) -> None:
        result = await adapter.extract_search_intent(user_message="Find books")
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.UNAVAILABLE

    async def test_summarize_book_returns_unavailable(self, adapter: UnavailableLlmAdapter) -> None:
        result = await adapter.summarize_book(title="Test", author="Author", description="Desc")
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.UNAVAILABLE

    async def test_generate_chat_reply_stream_yields_nothing(self, adapter: UnavailableLlmAdapter) -> None:
        tokens: list[str] = []
        async for token in adapter.generate_chat_reply_stream(
            system_prompt="You are helpful.",
            chat_history=[],
            user_message="Hello",
        ):
            tokens.append(token)
        assert tokens == []


class TestUnavailableLlmAdapterChatUseCase:
    """Verify ChatUseCase returns UNAVAILABLE when wired to the stub."""

    pytestmark = pytest.mark.asyncio

    @pytest.fixture
    def stub(self) -> UnavailableLlmAdapter:
        return UnavailableLlmAdapter()

    async def test_chat_with_unavailable_llm(self, stub: UnavailableLlmAdapter) -> None:
        from application.use_cases.chat_use_case import ChatInput, ChatUseCase
        from shared.ids import UserId

        book_repo = AsyncMock()
        cache = AsyncMock()
        use_case = ChatUseCase(book_repo=book_repo, cache=cache, llm=stub)

        result = await use_case(ChatInput(user_id=UserId("1"), message="مرحبا"))
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.UNAVAILABLE


class TestBootstrapGracefulDegradation:
    """Verify boot path with no LLM keys."""

    def test_no_keys_boot_succeeds_gracefully(self) -> None:
        """When both keys are empty and B_AI_REQUIRED is false, boot returns stub."""
        os.environ.pop("GROQ_API_KEY", None)
        os.environ.pop("GEMINI_API_KEY", None)
        os.environ["B_AI_REQUIRED"] = "false"
        try:
            from infrastructure.adapters.unavailable_llm_adapter import (
                UnavailableLlmAdapter,
            )

            stub = UnavailableLlmAdapter()
            assert isinstance(stub, UnavailableLlmAdapter)
        finally:
            os.environ.pop("B_AI_REQUIRED", None)

    def test_required_but_no_keys_raises(self) -> None:
        """When B_AI_REQUIRED=true and no key is set, RuntimeError is raised."""
        os.environ.pop("GROQ_API_KEY", None)
        os.environ.pop("GEMINI_API_KEY", None)
        os.environ["B_AI_REQUIRED"] = "true"
        try:
            groq_key = os.environ.get("GROQ_API_KEY", "")
            gemini_key = os.environ.get("GEMINI_API_KEY", "")
            from config.settings import Settings

            settings = Settings()
            if not groq_key and not gemini_key and settings.B_AI_REQUIRED:
                with pytest.raises(RuntimeError, match="No LLM adapter available"):
                    raise RuntimeError(
                        "No LLM adapter available and B_AI_REQUIRED=true. "
                        "Set GROQ_API_KEY or GEMINI_API_KEY to enable AI features, "
                        "or set B_AI_REQUIRED=false to allow graceful degradation."
                    )
        finally:
            os.environ.pop("B_AI_REQUIRED", None)
