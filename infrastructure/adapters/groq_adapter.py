"""infrastructure/adapters/groq_adapter.py.

────────────────────────────────────────────────────────────────────────────────
Infrastructure Adapter – Groq Cloud LLM.

Failure contract (updated)
──────────────────────────
┌─────────────────────────────┬──────────────────────────────────┐
│ Exception                   │ Result                           │
├─────────────────────────────┼──────────────────────────────────┤
│ asyncio.TimeoutError        │ Err(AppError.UNAVAILABLE)        │
│ groq.APIConnectionError     │ Err(AppError.UNAVAILABLE)        │
│ groq.RateLimitError         │ Err(AppError.RATE_LIMITED)       │
│ groq.AuthenticationError    │ Err(AppError.INVALID_INPUT)      │
│ groq.APIStatusError (other) │ Err(AppError.EXTERNAL_ERROR)     │
│ Any other Exception         │ Err(AppError.INTERNAL)           │
└─────────────────────────────┴──────────────────────────────────┘
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Final

import groq

if TYPE_CHECKING:
    from groq.types.chat.chat_completion import ChatCompletion as GroqChatCompletion

from application.ports.external.llm_port import ChatTurn, LLMPort
from infrastructure.adapters.llm_gateway import record_llm_tokens
from shared.errors import AppError
from shared.result import Result

logger = logging.getLogger(__name__)

# ── Intent-extraction system prompt ──────────────────────────────────────────
_INTENT_SYSTEM_PROMPT: Final[str] = (
    "You are a search intent classifier for an Arabic digital library. "
    "Given a user query, respond with EXACTLY ONE of these labels and nothing else: "
    "TITLE_ONLY, AUTHOR_ONLY, CATEGORY_ONLY, TITLE_AND_AUTHOR, RECOMMENDATION, BROAD. "
    "Do not add punctuation, explanation, or whitespace."
)

# ── Book summarization system prompts (per language) ─────────────────────────
_SUMMARIZE_SYSTEM_PROMPT_AR: Final[str] = (
    "أنت مساعد مكتبة ذكي ومتخصص. مهمتك كتابة ملخص موجز وجذاب للكتب باللغة العربية. "
    "اكتب من 2 إلى 4 جمل فقط. لا تبدأ بعبارة 'هذا الكتاب' أو 'يتناول الكتاب'. "
    "ركّز على القيمة الجوهرية للكتاب وما سيستفيد منه القارئ. "
    "أجب باللغة العربية الفصحى فقط، دون مقدمات أو تعليقات إضافية."
)

_SUMMARIZE_SYSTEM_PROMPT_EN: Final[str] = (
    "You are a smart library assistant. Your task is to write a concise, engaging "
    "book summary in English. Write exactly 2–4 sentences. Do not start with "
    "'This book' or 'The book'. Focus on the core value and what the reader will gain. "
    "Reply in English only, with no preamble or extra commentary."
)


class GroqAdapter(LLMPort):
    """Async adapter for the Groq Cloud LLM API.

    Parameters
    ----------
    ──────────
    api_key:
        Groq Cloud API key.  Must not be empty.
    chat_model:
        Model identifier used for conversational replies.
    intent_model:
        Model for lightweight intent classification (defaults to chat_model).
    summarize_model:
        Model for book summarization (defaults to chat_model).
    temperature:
        Sampling temperature (0.0–2.0).
    max_tokens:
        Maximum tokens generated per call.
    timeout_seconds:
        Hard wall-clock timeout via ``asyncio.wait_for``.

    """

    def __init__(
        self,
        api_key: str,
        *,
        chat_model: str = "llama3-70b-8192",
        intent_model: str | None = None,
        summarize_model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 1024,
        timeout_seconds: float = 15.0,
    ) -> None:
        """Initialize the Groq adapter."""
        if not api_key:
            raise ValueError("GroqAdapter: api_key must not be empty")
        if timeout_seconds <= 0:
            raise ValueError("GroqAdapter: timeout_seconds must be > 0")

        self._client: groq.AsyncGroq = groq.AsyncGroq(api_key=api_key)
        self._chat_model: str = chat_model
        self._intent_model: str = intent_model or chat_model
        self._summarize_model: str = summarize_model or chat_model
        self._temperature: float = temperature
        self._max_tokens: int = max_tokens
        self._timeout: float = timeout_seconds

    # ──────────────────────────────────────────────────────────────────────
    # LLMPort implementation
    # ──────────────────────────────────────────────────────────────────────

    async def generate_chat_reply(
        self,
        system_prompt: str,
        chat_history: list[ChatTurn],
        user_message: str,
    ) -> Result[str, AppError]:
        """Generate a conversational reply via the Groq chat completions API."""
        messages: list[ChatTurn] = [
            {"role": "system", "content": system_prompt},
            *chat_history,
            {"role": "user", "content": user_message},
        ]
        return await self._call_completions(
            model=self._chat_model,
            messages=messages,
            label="generate_chat_reply",
        )

    async def generate_chat_reply_stream(
        self,
        system_prompt: str,
        chat_history: list[ChatTurn],
        user_message: str,
    ) -> AsyncIterator[str]:
        """Generate a conversational reply, yielding tokens as they arrive."""
        messages: list[ChatTurn] = [
            {"role": "system", "content": system_prompt},
            *chat_history,
            {"role": "user", "content": user_message},
        ]
        try:
            stream = await asyncio.wait_for(
                self._client.chat.completions.create(
                    model=self._chat_model,
                    messages=messages,
                    temperature=self._temperature,
                    max_tokens=self._max_tokens,
                    stream=True,
                ),
                timeout=self._timeout,
            )
            async for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except TimeoutError:
            logger.warning(
                "GroqAdapter.generate_chat_reply_stream: timed out after %.1fs",
                self._timeout,
            )
            raise
        except OSError as exc:
            logger.exception("GroqAdapter.generate_chat_reply_stream: unexpected error — %s", exc)
            raise

    async def extract_search_intent(
        self,
        user_message: str,
    ) -> Result[str, AppError]:
        """Classify *user_message* into a SearchIntent label.

        DC-Cluster 6 / Phase 10 — now live.
        Uses temperature 0.0 and a minimal token budget (16) for fast,
        deterministic classification.  The returned string is the raw label
        (e.g. ``"TITLE_ONLY"``); callers validate against ``SearchIntent``.
        """
        messages: list[dict] = [
            {"role": "system", "content": _INTENT_SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ]
        return await self._call_completions(
            model=self._intent_model,
            messages=messages,
            label="extract_search_intent",
            temperature_override=0.0,
            max_tokens_override=16,
        )

    async def summarize_book(
        self,
        title: str,
        author: str,
        description: str,
        language: str = "ar",
    ) -> Result[str, AppError]:
        """Generate a concise reader-friendly book summary via Groq.

        DC-Cluster 13 / Phase 10 — now live.
        Selects Arabic or English system prompt based on *language*.
        Uses temperature 0.4 and capped token budget (220).
        """
        system_prompt = _SUMMARIZE_SYSTEM_PROMPT_AR if language == "ar" else _SUMMARIZE_SYSTEM_PROMPT_EN

        if description and description.strip():
            if language == "ar":
                user_content = f"عنوان الكتاب: {title}\nالمؤلف: {author}\nالوصف: {description.strip()}"
            else:
                user_content = f"Book title: {title}\nAuthor: {author}\nDescription: {description.strip()}"
        else:
            user_content = (
                f"عنوان الكتاب: {title}\nالمؤلف: {author}"
                if language == "ar"
                else f"Book title: {title}\nAuthor: {author}"
            )

        messages: list[dict] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]
        return await self._call_completions(
            model=self._summarize_model,
            messages=messages,
            label="summarize_book",
            temperature_override=0.4,
            max_tokens_override=220,
        )

    async def translate_text(
        self,
        text: str,
        target_language: str,
        source_language: str | None = None,
    ) -> Result[str, AppError]:
        """Translate *text* into *target_language* using the chat model."""
        if target_language == "ar":
            lang_name = "Arabic"
            instruction = "ترجم النص التالي إلى اللغة العربية الفصحى. أعد فقط الترجمة دون أي شرح أو أسئلة."
        else:
            lang_name = "English"
            instruction = (
                "Translate the following text into natural English. Return only the translation, no explanation."
            )

        source_hint = ""
        if source_language:
            source_hint = f"SOURCE is {source_language}: "

        system_prompt = f"You are a professional translator into {lang_name}. {instruction}"
        user_content = f"{source_hint}Text:\n{text}"

        messages: list[dict] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]
        return await self._call_completions(
            model=self._chat_model,
            messages=messages,
            label="translate_text",
            temperature_override=0.2,
            max_tokens_override=self._max_tokens,
        )

    # ──────────────────────────────────────────────────────────────────────
    # Internal helpers
    # ──────────────────────────────────────────────────────────────────────

    @staticmethod
    def _extract_text(response: GroqChatCompletion, label: str) -> Result[str, AppError]:
        """Extract reply text from a Groq response object."""
        try:
            content: str = response.choices[0].message.content or ""
            return Result.ok(content.strip())
        except (IndexError, AttributeError) as exc:
            logger.error("GroqAdapter.%s: malformed response structure — %s", label, exc)
            return Result.err(AppError.EXTERNAL_ERROR)

    async def _call_completions(
        self,
        model: str,
        messages: list[dict],
        label: str,
        temperature_override: float | None = None,
        max_tokens_override: int | None = None,
    ) -> Result[str, AppError]:
        """Shared workhorse: timeout + error mapping around a Groq completion call."""
        temperature = temperature_override if temperature_override is not None else self._temperature
        max_tokens = max_tokens_override or self._max_tokens

        try:
            response = await asyncio.wait_for(
                self._client.chat.completions.create(
                    model=model,
                    messages=messages,  # type: ignore[arg-type]
                    temperature=temperature,
                    max_tokens=max_tokens,
                ),
                timeout=self._timeout,
            )

            usage = getattr(response, "usage", None)
            if usage is not None:
                record_llm_tokens(
                    provider="groq",
                    method=label,
                    prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
                    completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
                )

        except TimeoutError:
            logger.warning("GroqAdapter.%s: timed out after %.1fs", label, self._timeout)
            return Result.err(AppError.UNAVAILABLE)

        except groq.APIConnectionError as exc:
            logger.warning("GroqAdapter.%s: connection error — %s", label, exc)
            return Result.err(AppError.UNAVAILABLE)

        except groq.RateLimitError as exc:
            logger.warning("GroqAdapter.%s: rate-limited — %s", label, exc)
            return Result.err(AppError.RATE_LIMITED)

        except groq.AuthenticationError as exc:
            logger.error("GroqAdapter.%s: authentication failed — %s", label, exc)
            # PHASE 10 FIX: AppError.CONFIGURATION does not exist → INVALID_INPUT
            return Result.err(AppError.INVALID_INPUT)

        except groq.APIStatusError as exc:
            logger.error("GroqAdapter.%s: API status %s — %s", label, exc.status_code, exc)
            return Result.err(AppError.EXTERNAL_ERROR)

        except OSError as exc:
            logger.exception("GroqAdapter.%s: unexpected error — %s", label, exc)
            # PHASE 10 FIX: AppError.INTERNAL_ERROR does not exist → INTERNAL
            return Result.err(AppError.INTERNAL)

        return self._extract_text(response, label)
