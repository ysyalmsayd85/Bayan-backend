from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from application.use_cases.profile.get_login_history_use_case import (
    GetLoginHistoryInput,
    GetLoginHistoryOutput,
    GetLoginHistoryUseCase,
    LoginHistoryEntry,
)
from application.use_cases.profile.get_preferences_use_case import (
    GetPreferencesInput,
    GetPreferencesOutput,
    GetPreferencesUseCase,
)
from application.use_cases.profile.get_profile_use_case import (
    GetProfileInput,
    GetProfileOutput,
    GetProfileUseCase,
    ProfileMembershipOut,
)
from application.use_cases.profile.get_user_activity_use_case import (
    ActivityEntry,
    GetUserActivityInput,
    GetUserActivityOutput,
    GetUserActivityUseCase,
)
from application.use_cases.profile.get_user_stats_use_case import (
    GetUserStatsInput,
    GetUserStatsOutput,
    GetUserStatsUseCase,
    StatEntry,
)
from application.use_cases.profile.update_preferences_use_case import (
    UpdatePreferencesInput,
    UpdatePreferencesOutput,
    UpdatePreferencesUseCase,
)
from application.use_cases.profile.update_profile_use_case import (
    UpdateProfileInput,
    UpdateProfileOutput,
    UpdateProfileUseCase,
)
from application.use_cases.profile.upload_avatar_use_case import (
    UploadAvatarInput,
    UploadAvatarOutput,
    UploadAvatarUseCase,
    _detect_mime,
    _get_extension,
)
from domain.entities.login_event import LoginEvent
from domain.entities.user import User
from domain.entities.user_profile import UserProfile
from domain.value_objects.tenant_tier import TenantTier
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok

now = datetime.now(UTC)
user_id = UserId("test-user-id")
tenant_id = "test-tenant-id"


# ── _get_extension ─────────────────────────────────────────────


class TestGetExtension:
    def test_standard_extensions(self) -> None:
        assert _get_extension("photo.png") == ".png"
        assert _get_extension("photo.jpg") == ".jpg"
        assert _get_extension("photo.jpeg") == ".jpeg"
        assert _get_extension("photo.webp") == ".webp"
        assert _get_extension("photo.JPG") == ".jpg"
        assert _get_extension("photo.PNG") == ".png"

    def test_no_extension(self) -> None:
        assert _get_extension("photo") == ""

    def test_dotfile(self) -> None:
        assert _get_extension(".hidden") == ".hidden"


# ── _detect_mime ───────────────────────────────────────────────


class TestDetectMime:
    def test_png_magic(self) -> None:
        data = b"\x89PNG\r\n\x1a\n" + b"somemoredata"
        assert _detect_mime(data) == "image/png"

    def test_jpeg_magic(self) -> None:
        data = b"\xff\xd8" + b"somemoredata"
        assert _detect_mime(data) == "image/jpeg"

    def test_webp_magic(self) -> None:
        data = b"RIFF\x00\x00\x00\x00WEBP" + b"data"
        assert _detect_mime(data) == "image/webp"

    def test_unknown_bytes(self) -> None:
        assert _detect_mime(b"random data") == ""

    def test_empty_bytes(self) -> None:
        assert _detect_mime(b"") == ""


# ── GetLoginHistoryUseCase ─────────────────────────────────────


@pytest.mark.asyncio
class TestGetLoginHistoryUseCase:
    @pytest.fixture
    def login_event_repo(self) -> AsyncMock:
        return AsyncMock()

    @pytest.fixture
    def uc(self, login_event_repo: AsyncMock) -> GetLoginHistoryUseCase:
        return GetLoginHistoryUseCase(login_event_repo)

    async def test_success_with_events(self, uc: GetLoginHistoryUseCase, login_event_repo: AsyncMock) -> None:
        events = [
            LoginEvent(
                tenant_id=tenant_id,
                id="evt-1",
                provider="google",
                success=True,
                user_id=user_id,
                failure_reason=None,
                ip_address="127.0.0.1",
                attempted_at=now,
            ),
            LoginEvent(
                tenant_id=tenant_id,
                id="evt-2",
                provider="telegram",
                success=False,
                user_id=user_id,
                failure_reason="bad password",
                ip_address="10.0.0.1",
                attempted_at=now - timedelta(hours=1),
            ),
        ]
        login_event_repo.get_by_user_id.return_value = Ok(events)

        result = await uc(GetLoginHistoryInput(user_id=user_id))

        assert isinstance(result, Ok)
        output = result.unwrap()
        assert isinstance(output, GetLoginHistoryOutput)
        assert len(output.entries) == 2

        e0 = output.entries[0]
        assert e0.id == "evt-1"
        assert e0.provider == "google"
        assert e0.success is True
        assert e0.ip_address == "127.0.0.1"
        assert e0.failure_reason is None

        e1 = output.entries[1]
        assert e1.id == "evt-2"
        assert e1.provider == "telegram"
        assert e1.success is False
        assert e1.ip_address == "10.0.0.1"
        assert e1.failure_reason == "bad password"

        login_event_repo.get_by_user_id.assert_awaited_once_with(
            user_id,
            limit=50,
            offset=0,
        )

    async def test_success_empty(self, uc: GetLoginHistoryUseCase, login_event_repo: AsyncMock) -> None:
        login_event_repo.get_by_user_id.return_value = Ok([])

        result = await uc(GetLoginHistoryInput(user_id=user_id))

        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.entries == []

    async def test_repo_error(self, uc: GetLoginHistoryUseCase, login_event_repo: AsyncMock) -> None:
        login_event_repo.get_by_user_id.return_value = Err(AppError.INTERNAL)

        result = await uc(GetLoginHistoryInput(user_id=user_id))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INTERNAL


# ── GetPreferencesUseCase ──────────────────────────────────────


@pytest.mark.asyncio
class TestGetPreferencesUseCase:
    @pytest.fixture
    def user_repo(self) -> AsyncMock:
        return AsyncMock()

    @pytest.fixture
    def uc(self, user_repo: AsyncMock) -> GetPreferencesUseCase:
        return GetPreferencesUseCase(user_repo)

    async def test_returns_prefs_dict(self, uc: GetPreferencesUseCase, user_repo: AsyncMock) -> None:
        profile = UserProfile(
            tenant_id=tenant_id,
            user_id=user_id,
            bio="hello",
            preferred_style="عادي",
            favorite_genre="علمي",
        )
        user_repo.get_user_preferences.return_value = Ok(profile)

        result = await uc(GetPreferencesInput(user_id=user_id))

        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.prefs == {
            "preferred_style": "عادي",
            "favorite_genre": "علمي",
            "reading_history": True,
            "usage_data": True,
            "personalized_ads": False,
            "share_reading": True,
            "save_history": True,
            "use_recommendations": True,
            "show_activity": False,
        }

    async def test_uses_profile_values(self, uc: GetPreferencesUseCase, user_repo: AsyncMock) -> None:
        profile = UserProfile(
            tenant_id=tenant_id,
            user_id=user_id,
            preferred_style="م Dens",
            favorite_genre="فلسفة",
        )
        user_repo.get_user_preferences.return_value = Ok(profile)

        result = await uc(GetPreferencesInput(user_id=user_id))

        assert isinstance(result, Ok)
        prefs = result.unwrap().prefs
        assert prefs["preferred_style"] == "م Dens"
        assert prefs["favorite_genre"] == "فلسفة"

    async def test_stored_prefs_override_defaults(self, uc: GetPreferencesUseCase, user_repo: AsyncMock) -> None:
        profile = UserProfile(
            tenant_id=tenant_id,
            user_id=user_id,
            preferred_style="عادي",
            favorite_genre="علمي",
            preferences={"reading_history": False, "personalized_ads": True, "show_activity": True},
        )
        user_repo.get_user_preferences.return_value = Ok(profile)

        result = await uc(GetPreferencesInput(user_id=user_id))

        assert isinstance(result, Ok)
        prefs = result.unwrap().prefs
        assert prefs["reading_history"] is False
        assert prefs["personalized_ads"] is True
        assert prefs["show_activity"] is True
        assert prefs["share_reading"] is True

    async def test_repo_error(self, uc: GetPreferencesUseCase, user_repo: AsyncMock) -> None:
        user_repo.get_user_preferences.return_value = Err(AppError.NOT_FOUND)

        result = await uc(GetPreferencesInput(user_id=user_id))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND


# ── GetProfileUseCase ──────────────────────────────────────────


@pytest.mark.asyncio
class TestGetProfileUseCase:
    @pytest.fixture
    def user_repo(self) -> AsyncMock:
        return AsyncMock()

    @pytest.fixture
    def current_plan_uc(self) -> AsyncMock:
        return AsyncMock()

    @pytest.fixture
    def uc(self, user_repo: AsyncMock, current_plan_uc: AsyncMock) -> GetProfileUseCase:
        return GetProfileUseCase(user_repo, current_plan_uc)

    async def test_full_profile_with_membership(
        self,
        uc: GetProfileUseCase,
        user_repo: AsyncMock,
        current_plan_uc: AsyncMock,
    ) -> None:
        user = User(
            tenant_id=tenant_id,
            id=user_id,
            display_name="Ali",
            email="a@b.com",
            email_verified=True,
            avatar_url="av",
            created_at=now,
            updated_at=now,
        )
        profile = UserProfile(
            tenant_id=tenant_id,
            user_id=user_id,
            bio="hi",
            preferred_style="عادي",
            favorite_genre="علمي",
        )
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.get_user_preferences.return_value = Ok(profile)
        current_plan_uc.return_value = Ok(
            MagicMock(
                tenant_id=tenant_id,
                tier=TenantTier.PRO,
            )
        )

        result = await uc(GetProfileInput(user_id=user_id))

        assert isinstance(result, Ok)
        out = result.unwrap()
        assert out.name == "Ali"
        assert out.email == "a@b.com"
        assert out.email_verified is True
        assert out.avatar_url == "av"
        assert out.bio == "hi"
        assert out.membership is not None
        assert out.membership.tier == "pro"
        assert out.membership.tenant_id == tenant_id
        assert "max_books" in out.membership.limits
        assert "max_users" in out.membership.limits

    async def test_no_tenant_id_no_membership(
        self,
        uc: GetProfileUseCase,
        user_repo: AsyncMock,
        current_plan_uc: AsyncMock,
    ) -> None:
        user = User(
            tenant_id="",
            id=user_id,
            display_name="Ali",
        )
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.get_user_preferences.return_value = Err(AppError.NOT_FOUND)

        result = await uc(GetProfileInput(user_id=user_id))

        assert isinstance(result, Ok)
        out = result.unwrap()
        assert out.membership is None
        current_plan_uc.assert_not_called()

    async def test_plan_error_gives_none_membership(
        self,
        uc: GetProfileUseCase,
        user_repo: AsyncMock,
        current_plan_uc: AsyncMock,
    ) -> None:
        user = User(
            tenant_id=tenant_id,
            id=user_id,
            display_name="Ali",
        )
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.get_user_preferences.return_value = Ok(UserProfile(tenant_id=tenant_id, user_id=user_id))
        current_plan_uc.return_value = Err(AppError.NOT_FOUND)

        result = await uc(GetProfileInput(user_id=user_id))

        assert isinstance(result, Ok)
        out = result.unwrap()
        assert out.membership is None

    async def test_repo_error(self, uc: GetProfileUseCase, user_repo: AsyncMock) -> None:
        user_repo.get_by_id.return_value = Err(AppError.INTERNAL)

        result = await uc(GetProfileInput(user_id=user_id))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INTERNAL


# ── GetUserActivityUseCase ─────────────────────────────────────


@pytest.mark.asyncio
class TestGetUserActivityUseCase:
    @pytest.fixture
    def audit_repo(self) -> AsyncMock:
        return AsyncMock()

    @pytest.fixture
    def uc(self, audit_repo: AsyncMock) -> GetUserActivityUseCase:
        return GetUserActivityUseCase(audit_repo)

    async def test_success_with_events(self, uc: GetUserActivityUseCase, audit_repo: AsyncMock) -> None:
        evt1 = MagicMock(id="a1", action="login", metadata={"ip": "1.2.3.4"}, timestamp=now)
        evt2 = MagicMock(id="a2", action="logout", metadata={}, timestamp=now)
        audit_repo.get_events_by_actor.return_value = Ok(([evt1, evt2], 2))

        result = await uc(GetUserActivityInput(user_id=user_id))

        assert isinstance(result, Ok)
        out = result.unwrap()
        assert len(out.activities) == 2
        assert out.total == 2
        assert out.activities[0].action == "login"
        assert out.activities[1].action == "logout"

    async def test_empty_when_repo_errors(self, uc: GetUserActivityUseCase, audit_repo: AsyncMock) -> None:
        audit_repo.get_events_by_actor.return_value = Err(AppError.INTERNAL)

        result = await uc(GetUserActivityInput(user_id=user_id))

        assert isinstance(result, Ok)
        out = result.unwrap()
        assert out.activities == []
        assert out.total == 0

    async def test_empty_when_exception_raised(self, uc: GetUserActivityUseCase, audit_repo: AsyncMock) -> None:
        audit_repo.get_events_by_actor.side_effect = Exception("boom")

        result = await uc(GetUserActivityInput(user_id=user_id))

        assert isinstance(result, Ok)
        out = result.unwrap()
        assert out.activities == []
        assert out.total == 0


# ── GetUserStatsUseCase ────────────────────────────────────────


@pytest.mark.asyncio
class TestGetUserStatsUseCase:
    @pytest.fixture
    def user_repo(self) -> AsyncMock:
        return AsyncMock()

    @pytest.fixture
    def book_request_repo(self) -> AsyncMock:
        return AsyncMock()

    @pytest.fixture
    def library_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.count_saved_books.return_value = Ok(0)
        return repo

    @pytest.fixture
    def uc(
        self,
        user_repo: AsyncMock,
        book_request_repo: AsyncMock,
        library_repo: AsyncMock,
    ) -> GetUserStatsUseCase:
        return GetUserStatsUseCase(user_repo, book_request_repo, library_repo)

    async def test_full_stats_from_profile(
        self,
        uc: GetUserStatsUseCase,
        user_repo: AsyncMock,
        book_request_repo: AsyncMock,
        library_repo: AsyncMock,
    ) -> None:
        profile = UserProfile(
            tenant_id=tenant_id,
            user_id=user_id,
            total_downloads=42,
            total_actions=99,
            pending_requests=3,
        )
        user_repo.get_user_preferences.return_value = Ok(profile)
        book_request_repo.count_by_user.return_value = Ok(7)
        library_repo.count_saved_books.return_value = Ok(11)

        result = await uc(GetUserStatsInput(user_id=user_id))

        assert isinstance(result, Ok)
        stats = result.unwrap().stats
        expected = [
            StatEntry(key="downloads", label="Downloads", value=42),
            StatEntry(key="total_actions", label="Total Actions", value=99),
            StatEntry(key="pending_requests", label="Pending Requests", value=3),
            StatEntry(key="requests", label="Requests", value=7),
            StatEntry(key="saved_books", label="Saved Books", value=11),
        ]
        assert stats == expected
        library_repo.count_saved_books.assert_awaited_once_with(user_id)

    async def test_saved_books_falls_back_to_zero_when_library_errors(
        self,
        uc: GetUserStatsUseCase,
        user_repo: AsyncMock,
        book_request_repo: AsyncMock,
        library_repo: AsyncMock,
    ) -> None:
        profile = UserProfile(tenant_id=tenant_id, user_id=user_id)
        user_repo.get_user_preferences.return_value = Ok(profile)
        book_request_repo.count_by_user.return_value = Ok(0)
        library_repo.count_saved_books.return_value = Err(AppError.UNAVAILABLE)

        result = await uc(GetUserStatsInput(user_id=user_id))

        assert isinstance(result, Ok)
        stats = result.unwrap().stats
        assert stats[4] == StatEntry(key="saved_books", label="Saved Books", value=0)

    async def test_fallback_to_zero_when_profile_errors(
        self,
        uc: GetUserStatsUseCase,
        user_repo: AsyncMock,
        book_request_repo: AsyncMock,
    ) -> None:
        user_repo.get_user_preferences.return_value = Err(AppError.NOT_FOUND)
        book_request_repo.count_by_user.return_value = Ok(5)

        result = await uc(GetUserStatsInput(user_id=user_id))

        assert isinstance(result, Ok)
        stats = result.unwrap().stats
        assert stats[0] == StatEntry(key="downloads", label="Downloads", value=0)
        assert stats[1] == StatEntry(key="total_actions", label="Total Actions", value=0)
        assert stats[2] == StatEntry(key="pending_requests", label="Pending Requests", value=0)

    async def test_fallback_to_zero_when_book_request_errors(
        self,
        uc: GetUserStatsUseCase,
        user_repo: AsyncMock,
        book_request_repo: AsyncMock,
    ) -> None:
        profile = UserProfile(
            tenant_id=tenant_id,
            user_id=user_id,
            total_downloads=10,
            total_actions=20,
            pending_requests=30,
        )
        user_repo.get_user_preferences.return_value = Ok(profile)
        book_request_repo.count_by_user.return_value = Err(AppError.INTERNAL)

        result = await uc(GetUserStatsInput(user_id=user_id))

        assert isinstance(result, Ok)
        stats = result.unwrap().stats
        assert stats[3] == StatEntry(key="requests", label="Requests", value=0)
        assert stats[4] == StatEntry(key="saved_books", label="Saved Books", value=0)


# ── UpdatePreferencesUseCase ───────────────────────────────────


@pytest.mark.asyncio
class TestUpdatePreferencesUseCase:
    @pytest.fixture
    def user_repo(self) -> AsyncMock:
        return AsyncMock()

    @pytest.fixture
    def uc(self, user_repo: AsyncMock) -> UpdatePreferencesUseCase:
        return UpdatePreferencesUseCase(user_repo)

    async def test_updates_prefs(self, uc: UpdatePreferencesUseCase, user_repo: AsyncMock) -> None:
        existing = UserProfile(
            tenant_id=tenant_id,
            user_id=user_id,
            bio="hello",
            preferred_style="عادي",
            favorite_genre="علمي",
        )
        user_repo.get_user_preferences.return_value = Ok(existing)
        user_repo.save_user_preferences.return_value = Ok(None)

        input_dto = UpdatePreferencesInput(
            user_id=user_id,
            prefs={"preferred_style": "م Dens"},
        )
        result = await uc(input_dto)

        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.prefs == {"preferred_style": "م Dens"}
        user_repo.save_user_preferences.assert_awaited_once()

    async def test_updates_prefs_merges_existing(self, uc: UpdatePreferencesUseCase, user_repo: AsyncMock) -> None:
        existing = UserProfile(
            tenant_id=tenant_id,
            user_id=user_id,
            preferred_style="عادي",
            favorite_genre="علمي",
            preferences={"usage_data": False, "share_reading": True},
        )
        user_repo.get_user_preferences.return_value = Ok(existing)
        user_repo.save_user_preferences.return_value = Ok(None)

        input_dto = UpdatePreferencesInput(
            user_id=user_id,
            prefs={"share_reading": False},
        )
        result = await uc(input_dto)

        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.prefs == {"usage_data": False, "share_reading": False}
        saved_profile = user_repo.save_user_preferences.await_args.args[1]
        assert saved_profile.preferences == {"usage_data": False, "share_reading": False}
        assert saved_profile.preferred_style == "عادي"
        assert saved_profile.favorite_genre == "علمي"

    async def test_propagates_fetch_error(self, uc: UpdatePreferencesUseCase, user_repo: AsyncMock) -> None:
        user_repo.get_user_preferences.return_value = Err(AppError.NOT_FOUND)

        result = await uc(UpdatePreferencesInput(user_id=user_id, prefs={}))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_propagates_save_error(self, uc: UpdatePreferencesUseCase, user_repo: AsyncMock) -> None:
        existing = UserProfile(tenant_id=tenant_id, user_id=user_id)
        user_repo.get_user_preferences.return_value = Ok(existing)
        user_repo.save_user_preferences.return_value = Err(AppError.INTERNAL)

        result = await uc(UpdatePreferencesInput(user_id=user_id, prefs={}))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INTERNAL


# ── UpdateProfileUseCase ───────────────────────────────────────


@pytest.mark.asyncio
class TestUpdateProfileUseCase:
    @pytest.fixture
    def user_repo(self) -> AsyncMock:
        return AsyncMock()

    @pytest.fixture
    def uc(self, user_repo: AsyncMock) -> UpdateProfileUseCase:
        return UpdateProfileUseCase(user_repo)

    async def test_updates_name_and_avatar(self, uc: UpdateProfileUseCase, user_repo: AsyncMock) -> None:
        user = User(
            tenant_id=tenant_id,
            id=user_id,
            display_name="Ali",
            avatar_url="old.jpg",
        )
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.save.return_value = Ok(None)

        result = await uc(
            UpdateProfileInput(
                user_id=user_id,
                name="NewName",
                avatar_url="new.jpg",
            )
        )

        assert isinstance(result, Ok)
        out = result.unwrap()
        assert out.name == "NewName"
        assert out.avatar_url == "new.jpg"
        user_repo.save.assert_awaited_once()

    async def test_updates_bio(self, uc: UpdateProfileUseCase, user_repo: AsyncMock) -> None:
        user = User(
            tenant_id=tenant_id,
            id=user_id,
            display_name="Ali",
            avatar_url="av.jpg",
        )
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.get_user_preferences.return_value = Ok(
            UserProfile(tenant_id=tenant_id, user_id=user_id, bio="old bio"),
        )
        user_repo.save.return_value = Ok(None)

        result = await uc(
            UpdateProfileInput(
                user_id=user_id,
                bio="new bio",
            )
        )

        assert isinstance(result, Ok)
        out = result.unwrap()
        assert out.bio == "new bio"
        user_repo.get_user_preferences.assert_awaited_once()

    async def test_no_changes(self, uc: UpdateProfileUseCase, user_repo: AsyncMock) -> None:
        user = User(
            tenant_id=tenant_id,
            id=user_id,
            display_name="Ali",
            avatar_url="av.jpg",
        )
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.save.return_value = Ok(None)

        result = await uc(UpdateProfileInput(user_id=user_id))

        assert isinstance(result, Ok)
        out = result.unwrap()
        assert out.name == "Ali"
        assert out.avatar_url == "av.jpg"
        assert out.bio is None

    async def test_repo_error_on_fetch(self, uc: UpdateProfileUseCase, user_repo: AsyncMock) -> None:
        user_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        result = await uc(UpdateProfileInput(user_id=user_id))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_repo_error_on_save(self, uc: UpdateProfileUseCase, user_repo: AsyncMock) -> None:
        user = User(tenant_id=tenant_id, id=user_id, display_name="Ali")
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.save.return_value = Err(AppError.INTERNAL)

        result = await uc(UpdateProfileInput(user_id=user_id, name="Test"))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INTERNAL


# ── UploadAvatarUseCase ────────────────────────────────────────


@pytest.mark.asyncio
class TestUploadAvatarUseCase:
    @pytest.fixture
    def user_repo(self) -> AsyncMock:
        return AsyncMock()

    @pytest.fixture
    def file_storage(self) -> AsyncMock:
        return AsyncMock()

    @pytest.fixture
    def uc(self, user_repo: AsyncMock, file_storage: AsyncMock) -> UploadAvatarUseCase:
        return UploadAvatarUseCase(user_repo, file_storage)

    async def test_success_with_png(
        self,
        uc: UploadAvatarUseCase,
        user_repo: AsyncMock,
        file_storage: AsyncMock,
    ) -> None:
        png_data = (
            b"\x89PNG\r\n\x1a\n"
            + b"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        )
        file_storage.save_file.return_value = Ok("avatars/uid/photo.png")
        file_storage.get_public_url.return_value = Ok("https://cdn.example/avatars/uid/photo.png")
        user = User(tenant_id=tenant_id, id=user_id, avatar_url=None)
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.save.return_value = Ok(None)

        result = await uc(
            UploadAvatarInput(
                user_id=user_id,
                file_data=png_data,
                filename="photo.png",
            )
        )

        assert isinstance(result, Ok)
        out = result.unwrap()
        assert out.avatar_url == "https://cdn.example/avatars/uid/photo.png"
        file_storage.save_file.assert_awaited_once()
        user_repo.save.assert_awaited_once()

    async def test_file_too_large(
        self,
        uc: UploadAvatarUseCase,
    ) -> None:
        large_data = b"x" * (5 * 1024 * 1024 + 1)

        result = await uc(
            UploadAvatarInput(
                user_id=user_id,
                file_data=large_data,
                filename="photo.png",
            )
        )

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.FILE_TOO_LARGE

    async def test_invalid_extension(
        self,
        uc: UploadAvatarUseCase,
    ) -> None:
        result = await uc(
            UploadAvatarInput(
                user_id=user_id,
                file_data=b"small",
                filename="photo.exe",
            )
        )

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INVALID_INPUT

    async def test_invalid_mime_guessed(
        self,
        uc: UploadAvatarUseCase,
    ) -> None:
        result = await uc(
            UploadAvatarInput(
                user_id=user_id,
                file_data=b"text content",
                filename="photo.txt",
            )
        )

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INVALID_INPUT

    async def test_invalid_mime_detected(
        self,
        uc: UploadAvatarUseCase,
        user_repo: AsyncMock,
        file_storage: AsyncMock,
    ) -> None:
        with patch(
            "application.use_cases.profile.upload_avatar_use_case.mimetypes.guess_type", return_value=(None, None)
        ):
            result = await uc(
                UploadAvatarInput(
                    user_id=user_id,
                    file_data=b"not an image",
                    filename="photo.png",
                )
            )

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INVALID_INPUT

    async def test_fallback_on_get_public_url_error(
        self,
        uc: UploadAvatarUseCase,
        user_repo: AsyncMock,
        file_storage: AsyncMock,
    ) -> None:
        png_data = b"\x89PNG\r\n\x1a\n" + b"some data"
        file_storage.save_file.return_value = Ok("avatars/uid/photo.png")
        file_storage.get_public_url.return_value = Err(AppError.UNAVAILABLE)
        user = User(tenant_id=tenant_id, id=user_id, avatar_url=None)
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.save.return_value = Ok(None)

        result = await uc(
            UploadAvatarInput(
                user_id=user_id,
                file_data=png_data,
                filename="photo.png",
            )
        )

        assert isinstance(result, Ok)
        out = result.unwrap()
        assert out.avatar_url == "avatars/uid/photo.png"

    async def test_repo_error(
        self,
        uc: UploadAvatarUseCase,
        user_repo: AsyncMock,
        file_storage: AsyncMock,
    ) -> None:
        png_data = b"\x89PNG\r\n\x1a\n" + b"some data"
        file_storage.save_file.return_value = Ok("avatars/uid/photo.png")
        file_storage.get_public_url.return_value = Ok("https://cdn.example/photo.png")
        user_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        result = await uc(
            UploadAvatarInput(
                user_id=user_id,
                file_data=png_data,
                filename="photo.png",
            )
        )

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND
