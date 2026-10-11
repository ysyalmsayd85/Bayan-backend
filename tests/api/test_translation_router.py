"""Router tests for translation_router.py — POST /translate."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.use_cases.translation.translate_text_uc import (
    TranslateTextInput,
    TranslateTextOutput,
    TranslateTextUseCase,
)
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import get_translate_text_uc
from presentation.api.rate_limiter import per_user_request_limiter
from presentation.api.routers.translation_router import router
from shared.errors import AppError
from shared.ids import UserId, mk_user_id
from shared.result import Err, Ok


@pytest.fixture
def uc() -> AsyncMock:
    return AsyncMock(spec=TranslateTextUseCase)


@pytest.fixture
def app(uc: AsyncMock) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_translate_text_uc] = lambda: uc
    app.dependency_overrides[get_current_user] = lambda: UserId(mk_user_id())
    app.dependency_overrides[per_user_request_limiter] = lambda: None
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def _translate_body(*, text: str = "Hello", target: str = "ar", source: str | None = None) -> dict:
    body: dict = {"text": text, "target_language": target}
    if source is not None:
        body["source_language"] = source
    return body


class TestTranslateText:
    def test_translate_ok(self, client: TestClient, uc: AsyncMock) -> None:
        uc.return_value = Ok(TranslateTextOutput(translated="مرحبا", target_language="ar"))
        resp = client.post("/translate", json=_translate_body())
        assert resp.status_code == 200
        # H-007: the response field is ``translated_text`` (frontend contract),
        # not the old ``translated`` name.
        assert resp.json() == {"translated_text": "مرحبا", "target_language": "ar"}
        input_dto = uc.call_args.args[0]
        assert isinstance(input_dto, TranslateTextInput)
        assert input_dto.text == "Hello"
        assert input_dto.target_language == "ar"
        assert input_dto.source_language is None

    def test_translate_expanded_locale_accepted(self, client: TestClient, uc: AsyncMock) -> None:
        # H-007: the schema now accepts every frontend locale, not just ar|en.
        uc.return_value = Ok(TranslateTextOutput(translated="नमस्ते", target_language="hi"))
        resp = client.post("/translate", json=_translate_body(target="hi"))
        assert resp.status_code == 200
        assert resp.json() == {"translated_text": "नमस्ते", "target_language": "hi"}
        input_dto = uc.call_args.args[0]
        assert input_dto.target_language == "hi"

    def test_translate_with_source_language(self, client: TestClient, uc: AsyncMock) -> None:
        uc.return_value = Ok(TranslateTextOutput(translated="Hello", target_language="en"))
        resp = client.post(
            "/translate",
            json=_translate_body(text="مرحبا", target="en", source="ar"),
        )
        assert resp.status_code == 200
        input_dto = uc.call_args.args[0]
        assert input_dto.source_language == "ar"

    def test_rejects_empty_text(self, client: TestClient, uc: AsyncMock) -> None:
        resp = client.post("/translate", json=_translate_body(text=""))
        assert resp.status_code == 422
        uc.assert_not_awaited()

    def test_rejects_invalid_target_language(self, client: TestClient, uc: AsyncMock) -> None:
        resp = client.post("/translate", json=_translate_body(target="xx"))
        assert resp.status_code == 422
        uc.assert_not_awaited()

    def test_rejects_invalid_source_language(self, client: TestClient, uc: AsyncMock) -> None:
        resp = client.post("/translate", json=_translate_body(source="de"))
        assert resp.status_code == 422
        uc.assert_not_awaited()

    def test_maps_use_case_error_to_http(self, client: TestClient, uc: AsyncMock) -> None:
        uc.return_value = Err(AppError.UNAVAILABLE)
        resp = client.post("/translate", json=_translate_body())
        assert resp.status_code == 503

    def test_requires_auth(self) -> None:
        from fastapi import HTTPException

        app_no_auth = FastAPI()
        app_no_auth.include_router(router)
        app_no_auth.dependency_overrides[get_translate_text_uc] = lambda: AsyncMock(spec=TranslateTextUseCase)
        app_no_auth.dependency_overrides[per_user_request_limiter] = lambda: None

        def _unauthorized() -> UserId:
            raise HTTPException(
                status_code=401,
                detail={"detail": "Missing Authorization header.", "code": "UNAUTHENTICATED"},
            )

        app_no_auth.dependency_overrides[get_current_user] = _unauthorized
        resp = TestClient(app_no_auth).post("/translate", json=_translate_body())
        assert resp.status_code == 401
