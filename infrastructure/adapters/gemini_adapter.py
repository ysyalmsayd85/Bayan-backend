"""infrastructure/adapters/gemini_adapter.py.

Infrastructure Adapter – Google Gemini LLM (using new google-genai library).

Updated for: google-genai (the new SDK)
Replaces the deprecated google.generativeai
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Any, Final

# المكتبة الجديدة
from google import genai
from google.genai import types
from google.genai.errors import ClientError, ServerError

from application.ports.external.llm_port import ChatTurn, LLMPort
from infrastructure.adapters.llm_gateway import record_llm_tokens
from shared.errors import AppError
from shared.result import Result

logger = logging.getLogger(__name__)

# ── Defaults ──────────────────────────────────────────────────────────────────

_DEFAULT_CHAT_MODEL: Final[str] = "gemini-2.0-flash-lite"
_DEFAULT_INTENT_MODEL: Final[str] = "gemini-2.0-flash-lite"
_DEFAULT_TIMEOUT: Final[float] = 20.0
_DEFAULT_TEMPERATURE: Final[float] = 0.7
_DEFAULT_MAX_TOKENS: Final[int] = 1024

_INTENT_SYSTEM_PROMPT: Final[str] = (
    "You are a search-intent classifier for an Arabic digital library. "
    "Given a user query, respond with EXACTLY ONE of these labels and nothing else: "
    "TITLE_ONLY, AUTHOR_ONLY, CATEGORY_ONLY, TITLE_AND_AUTHOR, BROAD. "
    "No explanation, no punctuation, no whitespace around the label."
)

_ROLE_MAP: Final[dict[str, str]] = {
    "user": "user",
    "assistant": "model",
}


def _convert_history_to_gemini(
    chat_history: list[dict[str, Any]],
) -> tuple[list[dict[str, str]], list[str]]:
    """Convert OpenAI-style history to Gemini format (new SDK)."""
    gemini_turns: list[dict[str, str]] = []
    extra_system_parts: list[str] = []

    for entry in chat_history:
        role: str = entry.get("role", "")
        content: str = entry.get("content", "")

        if role == "system":
            extra_system_parts.append(content)
            continue

        gemini_role = _ROLE_MAP.get(role)
        if gemini_role is None:
            logger.debug("_convert_history_to_gemini: ignoring unknown role %r", role)
            continue

        gemini_turns.append({"role": gemini_role, "content": content})

    return gemini_turns, extra_system_parts


class GeminiAdapter(LLMPort):
    """Async adapter for Google Gemini API using the new google-genai library.

    Role in the system (DC-Cluster 8 — Phase 10)
    ---------------------------------------------
    Acts as the *fallback* LLM when the primary provider (Groq) is
    unavailable or rate-limited.
    """

    def __init__(
        self,
        api_key: str,
        *,
        chat_model: str = _DEFAULT_CHAT_MODEL,
        intent_model: str = _DEFAULT_INTENT_MODEL,
        temperature: float = _DEFAULT_TEMPERATURE,
        max_output_tokens: int = _DEFAULT_MAX_TOKENS,
        timeout_seconds: float = _DEFAULT_TIMEOUT,
    ) -> None:
        """Initialize the Gemini adapter."""
        if not api_key:
            raise ValueError("GeminiAdapter: api_key must not be empty")
        if timeout_seconds <= 0:
            raise ValueError("GeminiAdapter: timeout_seconds must be > 0")

        self.api_key = api_key
        self._chat_model_name = chat_model
        self._intent_model_name = intent_model
        self._timeout = timeout_seconds
        self._temperature = temperature
        self._max_output_tokens = max_output_tokens

        # تهيئة العميل (new SDK)
        self._client: genai.Client | None = None
        self._init_client()

    def _init_client(self) -> None:
        """Initialize the Gemini client from google-genai."""
        self._client = genai.Client(api_key=self.api_key)

    async def _send_message(
        self,
        system_instruction: str | None,
        history: list[dict[str, str]],
        user_message: str,
        model_name: str,
        temperature: float,
        max_tokens: int,
        label: str,
    ) -> Result[str, AppError]:
        """Send a message to Gemini using the new SDK architecture."""
        if self._client is None:
            self._init_client()

        # [تم الإصلاح]: استبدال assert برمي خطأ صريح لتجاوز تحذير Bandit
        if self._client is None:
            raise RuntimeError("Gemini client failed to initialize")

        # بناء المحادثة حسب architecture الجديدة
        # Gemini API v2: نستخدم chat مع history

        try:
            # إنشاء جلسة دردشة جديدة عبر العميل غير المتزامن (aio)
            chat = self._client.aio.chats.create(
                model=model_name,
                config=types.GenerateContentConfig(
                    temperature=temperature,
                    max_output_tokens=max_tokens,
                    system_instruction=system_instruction if system_instruction else None,
                ),
            )

            # إضافة التاريخ إذا وجد
            if history:
                # إعادة بناء التاريخ في الجلسة الجديدة
                for turn in history:
                    if turn.get("role") == "user":
                        await asyncio.wait_for(
                            chat.send_message(turn["content"]),
                            timeout=self._timeout,
                        )
                    # نموذج الموديل يرد تلقائياً، لا نحتاج لإضافة رده يدوياً

            # إرسال الرسالة الجديدة
            response = await asyncio.wait_for(
                chat.send_message(user_message),
                timeout=self._timeout,
            )

            # استخراج النص من الرد
            if response and hasattr(response, "text"):
                usage_meta = getattr(response, "usage_metadata", None)
                if usage_meta is not None:
                    record_llm_tokens(
                        provider="gemini",
                        method=label,
                        prompt_tokens=getattr(usage_meta, "prompt_token_count", 0) or 0,
                        completion_tokens=getattr(usage_meta, "candidates_token_count", 0) or 0,
                    )
                # [تم الإصلاح]: التحقق من القيمة قبل استخدام strip لتجاوز خطأ Pyright
                text = (response.text or "").strip()
                if text:
                    return Result.ok(text)
                else:
                    logger.warning("GeminiAdapter.%s: empty response text", label)
                    return Result.err(AppError.EXTERNAL_ERROR)
            else:
                logger.warning("GeminiAdapter.%s: unexpected response format", label)
                return Result.err(AppError.EXTERNAL_ERROR)

        except TimeoutError:
            logger.warning("GeminiAdapter.%s: timed out after %.1fs", label, self._timeout)
            return Result.err(AppError.UNAVAILABLE)

        except ServerError as exc:
            if "deadline" in str(exc).lower() or "timeout" in str(exc).lower():
                logger.warning("GeminiAdapter.%s: server deadline/timeout — %s", label, exc)
                return Result.err(AppError.UNAVAILABLE)
            elif "unavailable" in str(exc).lower() or "503" in str(exc):
                logger.warning("GeminiAdapter.%s: service unavailable — %s", label, exc)
                return Result.err(AppError.UNAVAILABLE)
            elif "quota" in str(exc).lower() or "rate" in str(exc).lower():
                logger.warning("GeminiAdapter.%s: quota/rate-limit — %s", label, exc)
                return Result.err(AppError.RATE_LIMITED)
            else:
                logger.error("GeminiAdapter.%s: server error — %s", label, exc)
                return Result.err(AppError.EXTERNAL_ERROR)

        except ClientError as exc:
            if "permission" in str(exc).lower() or "api_key" in str(exc).lower():
                logger.error("GeminiAdapter.%s: permission/api key error — %s", label, exc)
                return Result.err(AppError.INVALID_INPUT)
            elif "invalid" in str(exc).lower():
                logger.error("GeminiAdapter.%s: invalid argument — %s", label, exc)
                return Result.err(AppError.EXTERNAL_ERROR)
            else:
                logger.error("GeminiAdapter.%s: client error — %s", label, exc)
                return Result.err(AppError.EXTERNAL_ERROR)

        except OSError as exc:
            logger.exception("GeminiAdapter.%s: unexpected error — %s", label, exc)
            return Result.err(AppError.INTERNAL)

    # ──────────────────────────────────────────────────────────────────────
    # LLMPort implementation
    # ──────────────────────────────────────────────────────────────────────

    async def generate_chat_reply(
        self,
        system_prompt: str,
        chat_history: list[dict[str, Any]],
        user_message: str,
    ) -> Result[str, AppError]:
        """Generate a conversational reply using Gemini."""
        gemini_history, extra_system = _convert_history_to_gemini(chat_history)

        combined_system = "\n\n".join(part for part in [system_prompt, *extra_system] if part.strip())

        return await self._send_message(
            system_instruction=combined_system if combined_system else None,
            history=gemini_history,
            user_message=user_message,
            model_name=self._chat_model_name,
            temperature=self._temperature,
            max_tokens=self._max_output_tokens,
            label="generate_chat_reply",
        )

    async def generate_chat_reply_stream(
        self,
        system_prompt: str,
        chat_history: list[ChatTurn],
        user_message: str,
    ) -> AsyncIterator[str]:
        """Generate a conversational reply, yielding tokens as they arrive."""
        gemini_history, extra_system = _convert_history_to_gemini(chat_history)
        combined_system = "\n\n".join(part for part in [system_prompt, *extra_system] if part.strip())

        if self._client is None:
            self._init_client()
        if self._client is None:
            raise RuntimeError("Gemini client failed to initialize")

        try:
            chat = self._client.aio.chats.create(
                model=self._chat_model_name,
                config=types.GenerateContentConfig(
                    temperature=self._temperature,
                    max_output_tokens=self._max_output_tokens,
                    system_instruction=combined_system if combined_system else None,
                ),
            )

            if gemini_history:
                for turn in gemini_history:
                    if turn.get("role") == "user":
                        await asyncio.wait_for(
                            chat.send_message(turn["content"]),
                            timeout=self._timeout,
                        )

            async for chunk in await chat.send_message_stream(user_message):
                text = getattr(chunk, "text", None) or ""
                if text:
                    yield text
        except TimeoutError:
            logger.warning(
                "GeminiAdapter.generate_chat_reply_stream: timed out after %.1fs",
                self._timeout,
            )
        except (ServerError, ClientError) as exc:
            logger.warning("GeminiAdapter.generate_chat_reply_stream: API error — %s", exc)
        except OSError as exc:
            logger.exception("GeminiAdapter.generate_chat_reply_stream: unexpected error — %s", exc)

    async def extract_search_intent(
        self,
        user_message: str,
    ) -> Result[str, AppError]:
        """Classify user_message into a SearchIntent label."""
        return await self._send_message(
            system_instruction=_INTENT_SYSTEM_PROMPT,
            history=[],
            user_message=user_message,
            model_name=self._intent_model_name,
            temperature=0.0,
            max_tokens=16,
            label="extract_search_intent",
        )

    async def summarize_book(
        self,
        title: str,
        author: str,
        description: str,
        language: str = "ar",
    ) -> Result[str, AppError]:
        """Generate a concise reader-friendly book summary via Gemini."""
        if language == "ar":
            system_prompt = (
                "أنت مساعد مكتبة ذكي. اكتب ملخصاً موجزاً للكتاب في 2–4 جمل "
                "باللغة العربية الفصحى. لا تبدأ بـ'هذا الكتاب'. ركّز على القيمة الجوهرية."
            )
            if description and description.strip():
                user_content = f"عنوان الكتاب: {title}\nالمؤلف: {author}\nالوصف: {description.strip()}"
            else:
                user_content = f"عنوان الكتاب: {title}\nالمؤلف: {author}"
        else:
            system_prompt = (
                "You are a smart library assistant. Write a concise book summary "
                "in 2–4 sentences in English. Do not start with 'This book'. "
                "Focus on core value."
            )
            if description and description.strip():
                user_content = f"Book title: {title}\nAuthor: {author}\nDescription: {description.strip()}"
            else:
                user_content = f"Book title: {title}\nAuthor: {author}"

        return await self._send_message(
            system_instruction=system_prompt,
            history=[],
            user_message=user_content,
            model_name=self._chat_model_name,
            temperature=self._temperature,
            max_tokens=self._max_output_tokens,
            label="summarize_book",
        )

    async def translate_text(
        self,
        text: str,
        target_language: str,
        source_language: str | None = None,
    ) -> Result[str, AppError]:
        """Translate *text* into *target_language* using the Gemini model."""
        if target_language == "ar":
            system_instruction = (
                "أنت مترجم محترف إلى العربية. أعد فقط الترجمة باللغة العربية الفصحى دون أي شرح أو أسئلة أو اقتباسات."
            )
        else:
            system_instruction = (
                "You are a professional translator into English. Return only the translation, no explanation or quotes."
            )

        source_hint = f"Source language: {source_language}.\n" if source_language else ""
        user_message = f"{source_hint}Text:\n{text}"

        return await self._send_message(
            system_instruction=system_instruction,
            history=[],
            user_message=user_message,
            model_name=self._chat_model_name,
            temperature=0.2,
            max_tokens=self._max_output_tokens,
            label="translate_text",
        )
