from __future__ import annotations

from pydantic import BaseModel, Field

# H-007: accept every locale the frontend can request, not just ar|en.
SUPPORTED_TRANSLATION_LOCALES = r"^(ar|en|hi|ur|fr|es|zh|bn|ru|pt)$"


class TranslateIn(BaseModel):
    text: str = Field(..., min_length=1, description="Source text to translate.")
    target_language: str = Field(
        ...,
        pattern=SUPPORTED_TRANSLATION_LOCALES,
        description="Target language (ar|en|hi|ur|fr|es|zh|bn|ru|pt).",
    )
    source_language: str | None = Field(
        default=None,
        pattern=SUPPORTED_TRANSLATION_LOCALES,
        description="Optional source language; auto-detected when omitted.",
    )


class TranslateOut(BaseModel):
    # H-007: frontend expects ``translated_text`` (the old ``translated`` name
    # was dropped silently by the client contract).
    translated_text: str
    target_language: str
