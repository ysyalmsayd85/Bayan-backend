"""HTTP router for the LLM-based translation feature (F6.4)."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends

from application.use_cases.translation.translate_text_uc import (
    TranslateTextInput,
    TranslateTextUseCase,
)
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import (
    get_translate_text_uc,
    http_error,
)
from presentation.api.rate_limiter import per_user_request_limiter
from presentation.api.schemas.translation_schema import TranslateIn, TranslateOut
from shared.ids import UserId

logger = logging.getLogger("bayan.api.translation")

router = APIRouter(prefix="/translate", tags=["translation"])


@router.post("", response_model=TranslateOut)
async def translate_text(
    body: TranslateIn,
    current_user: UserId = Depends(get_current_user),
    _rate_limit: None = Depends(per_user_request_limiter),
    uc: TranslateTextUseCase = Depends(get_translate_text_uc),
) -> TranslateOut:
    result = await uc(
        TranslateTextInput(
            text=body.text,
            target_language=body.target_language,
            source_language=body.source_language,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return TranslateOut(
        translated_text=output.translated,
        target_language=output.target_language,
    )
