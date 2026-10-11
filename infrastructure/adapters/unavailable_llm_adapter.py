"""LLM stub returned when no provider key is configured.

infrastructure/adapters/unavailable_llm_adapter.py
─────────────────────────────────────────────────────────────────────────────

Registered as both ``primary`` and ``fallback`` in ``LlmGateway`` when no
``GROQ_API_KEY`` **and** no ``GEMINI_API_KEY`` are present **and**
``B_AI_REQUIRED`` is not set to ``true``.  Every method returns
``Err(AppError.UNAVAILABLE)`` immediately so that callers never block on
an LLM that cannot exist.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator

from application.ports.external.llm_port import ChatTurn, LLMPort
from shared.errors import AppError
from shared.result import Err, Result

logger = logging.getLogger(__name__)


class UnavailableLlmAdapter(LLMPort):
    """No-op LLM adapter that always signals *unavailable*.

    Used for graceful degradation when the deployment has no LLM API key.
    The boot log carries a clear warning so operators know AI features are
    disabled.
    """

    def __init__(self) -> None:
        """Log the degraded state once on construction."""
        logger.warning(
            "[UnavailableLlmAdapter] AI features DISABLED — "
            "no GROQ_API_KEY / GEMINI_API_KEY configured. "
            "Chat and summarisation will return 'service unavailable'. "
            "Set B_AI_REQUIRED=true to enforce a hard-fail at boot."
        )

    async def generate_chat_reply(
        self,
        system_prompt: str,
        chat_history: list[ChatTurn],
        user_message: str,
    ) -> Result[str, AppError]:
        return Err(AppError.UNAVAILABLE)

    async def generate_chat_reply_stream(
        self,
        system_prompt: str,
        chat_history: list[ChatTurn],
        user_message: str,
    ) -> AsyncIterator[str]:
        return
        yield  # make it a generator

    async def extract_search_intent(
        self,
        user_message: str,
    ) -> Result[str, AppError]:
        return Err(AppError.UNAVAILABLE)

    async def summarize_book(
        self,
        title: str,
        author: str,
        description: str,
        language: str = "ar",
    ) -> Result[str, AppError]:
        return Err(AppError.UNAVAILABLE)

    async def translate_text(
        self,
        text: str,
        target_language: str,
        source_language: str | None = None,
    ) -> Result[str, AppError]:
        return Err(AppError.UNAVAILABLE)
