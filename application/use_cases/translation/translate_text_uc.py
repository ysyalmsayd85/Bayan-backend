"""Use Case: Translate text using the LLM (F6.4).

Provides LLM-backed translation between supported languages.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.external.llm_port import LLMPort
from shared.errors import AppError
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)

# H-007: every locale the frontend can request (must mirror
# presentation/api/schemas/translation_schema.py SUPPORTED_TRANSLATION_LOCALES).
_SUPPORTED_TARGETS = {"ar", "en", "hi", "ur", "fr", "es", "zh", "bn", "ru", "pt"}


@dataclass(frozen=True, slots=True, kw_only=True)
class TranslateTextInput:
    text: str
    target_language: str
    source_language: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class TranslateTextOutput:
    translated: str
    target_language: str


class TranslateTextUseCase:
    def __init__(self, llm: LLMPort) -> None:
        self._llm = llm

    async def __call__(
        self,
        input_dto: TranslateTextInput,
    ) -> Result[TranslateTextOutput, AppError]:
        text = (input_dto.text or "").strip()
        target = (input_dto.target_language or "").strip().lower()
        source = (input_dto.source_language or "").strip().lower() or None

        if not text:
            return Err(AppError.INVALID_INPUT)
        if target not in _SUPPORTED_TARGETS:
            return Err(AppError.INVALID_INPUT)
        if source and source not in _SUPPORTED_TARGETS:
            return Err(AppError.INVALID_INPUT)

        result = await self._llm.translate_text(
            text=text,
            target_language=target,
            source_language=source,
        )
        if result.is_err():
            return Err(result.unwrap_err())

        return Ok(
            TranslateTextOutput(
                translated=result.unwrap(),
                target_language=target,
            )
        )
