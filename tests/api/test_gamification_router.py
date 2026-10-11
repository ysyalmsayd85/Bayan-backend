"""Router tests for gamification_router.py — /users/me/gamification*."""

from __future__ import annotations

from datetime import UTC, date, datetime
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.use_cases.gamification.daily_checkin_uc import (
    DailyCheckinInput,
    DailyCheckinOutput,
    DailyCheckinUseCase,
)
from application.use_cases.gamification.get_gamification_state_uc import (
    GetGamificationStateInput,
    GetGamificationStateOutput,
    GetGamificationStateUseCase,
)
from application.use_cases.gamification.list_checkins_uc import (
    ListCheckinsInput,
    ListCheckinsOutput,
    ListCheckinsUseCase,
)
from domain.entities.gamification import Achievement, DailyCheckin, UserGamification
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import (
    get_daily_checkin_uc,
    get_gamification_state_uc,
    get_list_checkins_uc,
)
from presentation.api.routers.gamification_router import router
from shared.errors import AppError
from shared.ids import UserId, mk_user_id
from shared.result import Err, Ok

USER = UserId(mk_user_id())


def _state(*, streak: int = 3, points: int = 40) -> UserGamification:
    return UserGamification(
        user_id=USER,
        current_streak=streak,
        longest_streak=5,
        total_points=points,
        last_active_date=date(2026, 9, 6),
    )


def _achievement(key: str) -> Achievement:
    return Achievement(id=f"ach-{key}", key=key, title=f"Title {key}", description="desc", points=100)


@pytest.fixture
def state_uc() -> AsyncMock:
    return AsyncMock(spec=GetGamificationStateUseCase)


@pytest.fixture
def checkin_uc() -> AsyncMock:
    return AsyncMock(spec=DailyCheckinUseCase)


@pytest.fixture
def list_uc() -> AsyncMock:
    return AsyncMock(spec=ListCheckinsUseCase)


@pytest.fixture
def app(state_uc: AsyncMock, checkin_uc: AsyncMock, list_uc: AsyncMock) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_gamification_state_uc] = lambda: state_uc
    app.dependency_overrides[get_daily_checkin_uc] = lambda: checkin_uc
    app.dependency_overrides[get_list_checkins_uc] = lambda: list_uc
    app.dependency_overrides[get_current_user] = lambda: USER
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def _checkin_entity(*, d: date, points: int = 10) -> DailyCheckin:
    return DailyCheckin(
        id="checkin-1",
        user_id=USER,
        checkin_date=d,
        points_earned=points,
        created_at=datetime(2026, 9, 6, 8, 0, tzinfo=UTC),
    )


class TestGetState:
    def test_state_ok(self, client: TestClient, state_uc: AsyncMock) -> None:
        state_uc.return_value = Ok(
            GetGamificationStateOutput(
                state=_state(),
                achievements=[_achievement("streak_3"), _achievement("first_book")],
                earned_achievement_keys=["streak_3"],
            )
        )
        resp = client.get("/users/me/gamification")
        assert resp.status_code == 200
        data = resp.json()
        assert data["state"]["current_streak"] == 3
        assert data["state"]["total_points"] == 40
        earned = {a["key"]: a["earned"] for a in data["achievements"]}
        assert earned == {"streak_3": True, "first_book": False}
        input_dto = state_uc.call_args.args[0]
        assert isinstance(input_dto, GetGamificationStateInput)
        assert input_dto.user_id == USER

    def test_state_error(self, client: TestClient, state_uc: AsyncMock) -> None:
        state_uc.return_value = Err(AppError.UNAVAILABLE)
        resp = client.get("/users/me/gamification")
        assert resp.status_code == 503


class TestDailyCheckin:
    def test_checkin_creates_201(self, client: TestClient, checkin_uc: AsyncMock) -> None:
        checkin_uc.return_value = Ok(
            DailyCheckinOutput(
                state=_state(streak=4, points=50),
                checkin=_checkin_entity(d=date(2026, 9, 7)),
                new_achievements=["streak_3"],
            )
        )
        resp = client.post("/users/me/gamification/checkin")
        assert resp.status_code == 201
        data = resp.json()
        assert data["state"]["current_streak"] == 4
        assert data["checkin"]["points_earned"] == 10
        assert data["new_achievements"] == ["streak_3"]

    def test_checkin_conflict_409(self, client: TestClient, checkin_uc: AsyncMock) -> None:
        checkin_uc.return_value = Err(AppError.CONFLICT)
        resp = client.post("/users/me/gamification/checkin")
        assert resp.status_code == 409


class TestListCheckins:
    def test_list_default_pagination(self, client: TestClient, list_uc: AsyncMock) -> None:
        list_uc.return_value = Ok(
            ListCheckinsOutput(
                checkins=[
                    _checkin_entity(d=date(2026, 9, 7)),
                    _checkin_entity(d=date(2026, 9, 6)),
                ]
            )
        )
        resp = client.get("/users/me/gamification/checkins")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["checkins"]) == 2
        input_dto = list_uc.call_args.args[0]
        assert isinstance(input_dto, ListCheckinsInput)
        assert input_dto.limit == 30
        assert input_dto.offset == 0

    def test_list_custom_pagination(self, client: TestClient, list_uc: AsyncMock) -> None:
        list_uc.return_value = Ok(ListCheckinsOutput(checkins=[]))
        resp = client.get("/users/me/gamification/checkins?limit=5&offset=10")
        assert resp.status_code == 200
        input_dto = list_uc.call_args.args[0]
        assert input_dto.limit == 5
        assert input_dto.offset == 10


class TestAuthRequired:
    @staticmethod
    def _unauthorized_app(*ucs: AsyncMock) -> FastAPI:
        from fastapi import HTTPException

        app = FastAPI()
        app.include_router(router)
        for dep, uc in (
            (get_gamification_state_uc, ucs[0]),
            (get_daily_checkin_uc, ucs[1]),
            (get_list_checkins_uc, ucs[2]),
        ):
            app.dependency_overrides[dep] = lambda uc=uc: uc

        def _unauthorized() -> UserId:
            raise HTTPException(
                status_code=401,
                detail={"detail": "Missing Authorization header.", "code": "UNAUTHENTICATED"},
            )

        app.dependency_overrides[get_current_user] = _unauthorized
        return app

    def test_get_state_requires_auth(self, state_uc: AsyncMock, checkin_uc: AsyncMock, list_uc: AsyncMock) -> None:
        resp = TestClient(self._unauthorized_app(state_uc, checkin_uc, list_uc)).get("/users/me/gamification")
        assert resp.status_code == 401

    def test_checkin_requires_auth(self, state_uc: AsyncMock, checkin_uc: AsyncMock, list_uc: AsyncMock) -> None:
        resp = TestClient(self._unauthorized_app(state_uc, checkin_uc, list_uc)).post("/users/me/gamification/checkin")
        assert resp.status_code == 401

    def test_list_requires_auth(self, state_uc: AsyncMock, checkin_uc: AsyncMock, list_uc: AsyncMock) -> None:
        resp = TestClient(self._unauthorized_app(state_uc, checkin_uc, list_uc)).get("/users/me/gamification/checkins")
        assert resp.status_code == 401
