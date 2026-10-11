"""Unit tests for F6: Email OTP 2FA, chat edit/regenerate, translation."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from application.dto.chat_dto import ChatMessageDTO
from application.ports.external.llm_port import LLMPort
from application.use_cases.auth.send_otp_login_uc import (
    SendOtpLoginInput,
    SendOtpLoginUseCase,
)
from application.use_cases.auth.verify_otp_login_uc import (
    VerifyOtpLoginInput,
    VerifyOtpLoginUseCase,
)
from application.use_cases.chat.edit_chat_message_uc import (
    EditChatMessageInput,
    EditChatMessageUseCase,
)
from application.use_cases.translation.translate_text_uc import (
    TranslateTextInput,
    TranslateTextUseCase,
)
from shared.codes import hash_otp_code
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok

UID = UserId("u-test-123")
MSG_ID = "msg-123"


def _msg_dto(role: str = "user", content: str = "hi") -> ChatMessageDTO:
    from datetime import UTC, datetime

    return ChatMessageDTO(
        id=MSG_ID,
        user_id=UID,
        role=role,
        content=content,
        created_at=datetime.now(tz=UTC),
    )


# ── F6.1: Email OTP 2FA ──────────────────────────────────────────────────────


class TestSendOtpLoginUseCase:
    async def test_sends_code_and_stores_in_token_store(self) -> None:
        email_port = AsyncMock()
        token_store = AsyncMock()
        uc = SendOtpLoginUseCase(
            email_port=email_port,
            token_store=token_store,
            otp_ttl_seconds=300,
        )
        result = await uc(SendOtpLoginInput(user_id=UID, email="a@b.com"))
        assert result.is_ok()
        token_store.setex.assert_called_once()
        email_port.send_verification_code.assert_called_once()

    async def test_returns_unavailable_on_email_failure(self) -> None:
        email_port = MagicMock()
        email_port.send_verification_code = AsyncMock(side_effect=RuntimeError("smtp down"))
        token_store = AsyncMock()
        uc = SendOtpLoginUseCase(email_port=email_port, token_store=token_store)
        result = await uc(SendOtpLoginInput(user_id=UID, email="a@b.com"))
        assert result.is_err()
        assert result.unwrap_err() == AppError.UNAVAILABLE


class TestVerifyOtpLoginUseCase:
    async def test_verify_valid_code_issues_session(self) -> None:
        token_store = AsyncMock()
        token_store.consume.return_value = str(UID)
        issue = AsyncMock()
        issue.return_value = Ok(
            MagicMock(
                access_token="at",
                refresh_token="rt",
                expires_in=900,
                session=MagicMock(tenant_id="t"),
            )
        )
        uc = VerifyOtpLoginUseCase(
            token_store=token_store,
            issue_session_use_case=issue,
        )
        result = await uc(VerifyOtpLoginInput(user_id=UID, code="123456"))
        assert result.is_ok()
        output = result.unwrap()
        assert output.access_token == "at"
        # F-001 (5.6.4): the code is never stored raw — the key uses its digest.
        expected_key = "otp:login:u-test-123:" + hash_otp_code("123456")
        assert token_store.consume.await_args.args[0] == expected_key
        assert "123456" not in expected_key

    async def test_invalid_code_fails(self) -> None:
        token_store = AsyncMock()
        token_store.consume.return_value = None
        issue = AsyncMock()
        uc = VerifyOtpLoginUseCase(
            token_store=token_store,
            issue_session_use_case=issue,
        )
        result = await uc(VerifyOtpLoginInput(user_id=UID, code="000000"))
        assert result.is_err()
        assert result.unwrap_err() == AppError.VERIFICATION_CODE_INVALID
        issue.assert_not_called()


# ── F6.3: Chat editing ───────────────────────────────────────────────────────


class TestEditChatMessageUseCase:
    def _repo(self, msg_dto, updated_dto=None):
        repo = MagicMock()
        repo.get_by_id = AsyncMock(return_value=Ok(msg_dto))
        repo.update_user_message = AsyncMock(return_value=Ok(updated_dto or msg_dto))
        return repo

    async def test_edit_user_message(self) -> None:
        repo = self._repo(_msg_dto(role="user", content="old"))
        uc = EditChatMessageUseCase(chat_repo=repo)
        result = await uc(EditChatMessageInput(user_id=UID, message_id=MSG_ID, content="new"))
        assert result.is_ok()
        repo.update_user_message.assert_called_once_with(
            message_id=MSG_ID,
            user_id=UID,
            content="new",
        )

    async def test_rejects_empty_content(self) -> None:
        repo = MagicMock()
        uc = EditChatMessageUseCase(chat_repo=repo)
        result = await uc(EditChatMessageInput(user_id=UID, message_id=MSG_ID, content="  "))
        assert result.is_err()
        assert result.unwrap_err() == AppError.INVALID_INPUT

    async def test_rejects_missing_message(self) -> None:
        repo = MagicMock()
        repo.get_by_id = AsyncMock(return_value=Ok(None))
        uc = EditChatMessageUseCase(chat_repo=repo)
        result = await uc(EditChatMessageInput(user_id=UID, message_id="nope", content="x"))
        assert result.is_err()
        assert result.unwrap_err() == AppError.NOT_FOUND

    async def test_rejects_assistant_message(self) -> None:
        repo = MagicMock()
        repo.get_by_id = AsyncMock(return_value=Ok(_msg_dto(role="assistant", content="old")))
        uc = EditChatMessageUseCase(chat_repo=repo)
        result = await uc(EditChatMessageInput(user_id=UID, message_id=MSG_ID, content="x"))
        assert result.is_err()
        assert result.unwrap_err() == AppError.INVALID_INPUT


# ── F6.4: Translation ────────────────────────────────────────────────────────


class TestTranslateTextUseCase:
    async def test_translates_to_arabic(self) -> None:
        llm = AsyncMock(spec=LLMPort)
        llm.translate_text.return_value = Ok("مرحباً بالعالم")
        uc = TranslateTextUseCase(llm=llm)
        result = await uc(TranslateTextInput(text="Hello world", target_language="ar"))
        assert result.is_ok()
        assert result.unwrap().translated == "مرحباً بالعالم"
        llm.translate_text.assert_called_once_with(
            text="Hello world",
            target_language="ar",
            source_language=None,
        )

    async def test_rejects_unsupported_target(self) -> None:
        llm = AsyncMock(spec=LLMPort)
        uc = TranslateTextUseCase(llm=llm)
        result = await uc(TranslateTextInput(text="hi", target_language="xx"))
        assert result.is_err()
        assert result.unwrap_err() == AppError.INVALID_INPUT

    async def test_rejects_empty_text(self) -> None:
        llm = AsyncMock(spec=LLMPort)
        uc = TranslateTextUseCase(llm=llm)
        result = await uc(TranslateTextInput(text="", target_language="en"))
        assert result.is_err()
        assert result.unwrap_err() == AppError.INVALID_INPUT

    async def test_propagates_llm_error(self) -> None:
        llm = AsyncMock(spec=LLMPort)
        llm.translate_text.return_value = Err(AppError.RATE_LIMITED)
        uc = TranslateTextUseCase(llm=llm)
        result = await uc(TranslateTextInput(text="hi", target_language="en"))
        assert result.is_err()
        assert result.unwrap_err() == AppError.RATE_LIMITED
