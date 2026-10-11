# mypy: ignore-errors
"""Tests for batch 2 remaining use cases.

tests/test_remaining_uc_batch2.py
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from application.dto.chat_dto import SendChatMessageInput, SendChatMessageOutput
from application.use_cases.auth.assign_role_use_case import (
    AssignRoleInput,
    AssignRoleUseCase,
)
from application.use_cases.auth.check_permission_use_case import (
    CheckPermissionInput,
    CheckPermissionUseCase,
)
from application.use_cases.auth.confirm_email_change_use_case import (
    ConfirmEmailChangeInput,
    ConfirmEmailChangeUseCase,
)
from application.use_cases.auth.list_roles_use_case import (
    ListRolesInput,
    ListRolesUseCase,
)
from application.use_cases.auth.permission_service import PermissionService
from application.use_cases.auth.request_account_deletion_use_case import (
    RequestAccountDeletionInput,
    RequestAccountDeletionUseCase,
)
from application.use_cases.auth.restore_account_use_case import (
    RestoreAccountInput,
    RestoreAccountUseCase,
)
from application.use_cases.auth.revoke_role_use_case import (
    RevokeRoleInput,
    RevokeRoleUseCase,
)
from application.use_cases.auth.send_verification_email_uc import (
    SendVerificationEmailInput,
    SendVerificationEmailUseCase,
)
from application.use_cases.auth.verify_2fa_use_case import (
    Verify2faInput,
    Verify2faUseCase,
)
from application.use_cases.chat.send_chat_message_uc import SendChatMessageUseCase
from application.use_cases.chat_use_case import ChatInput, ChatOutput
from application.use_cases.compliance.list_my_reports_uc import (
    ListMyReportsInput,
    ListMyReportsUseCase,
)
from application.use_cases.compliance.report_content_uc import (
    ReportContentInput,
    ReportContentUseCase,
)
from application.use_cases.compliance.report_review_uc import (
    ReportReviewInput,
    ReportReviewUseCase,
)
from application.use_cases.compliance.resolve_content_report_uc import (
    ResolveContentReportInput,
    ResolveContentReportUseCase,
)
from application.use_cases.create_ingestion_jobs_use_case import (
    CreateIngestionJobsInput,
    CreateIngestionJobsUseCase,
    IngestItem,
)
from application.use_cases.gamification.daily_checkin_uc import (
    DailyCheckinInput,
    DailyCheckinUseCase,
)
from application.use_cases.gamification.get_gamification_state_uc import (
    GetGamificationStateInput,
    GetGamificationStateUseCase,
)
from application.use_cases.gamification.list_checkins_uc import (
    ListCheckinsInput,
    ListCheckinsUseCase,
)
from domain.entities.content_report import ContentReport
from domain.entities.gamification import (
    Achievement,
    DailyCheckin,
    UserAchievement,
    UserGamification,
)
from domain.entities.role import Role
from domain.entities.user import User
from domain.entities.user_totp import UserTotp
from domain.value_objects.user_status import UserStatus
from shared.errors import AppError
from shared.ids import RoleId, TenantId, UserId
from shared.result import Err, Ok
from shared.time_utils import utc_now

USER_ID = UserId("test-user-1")
TENANT_ID = TenantId("tenant-1")
NOW = datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC)
TODAY = date(2025, 6, 1)


# ══════════════════════════════════════════════════════════════════════════════
# Helpers
# ══════════════════════════════════════════════════════════════════════════════


def _make_user(
    *,
    status: UserStatus = UserStatus.ACTIVE,
    email: str | None = "test@example.com",
    email_verified: bool = False,
    pending_email: str | None = None,
    pending_email_code: str | None = None,
    pending_email_code_expires_at: datetime | None = None,
) -> User:
    return User(
        tenant_id=TENANT_ID,
        id=USER_ID,
        display_name="Test User",
        email=email,
        email_verified=email_verified,
        status=status,
        pending_email=pending_email,
        pending_email_code=pending_email_code,
        pending_email_code_expires_at=pending_email_code_expires_at,
        created_at=NOW,
        updated_at=NOW,
    )


def _make_gamification_state(
    *,
    current_streak: int = 0,
    longest_streak: int = 0,
    total_points: int = 0,
    last_active_date: date | None = None,
) -> UserGamification:
    return UserGamification(
        user_id=USER_ID,
        current_streak=current_streak,
        longest_streak=longest_streak,
        total_points=total_points,
        last_active_date=last_active_date,
        created_at=NOW,
        updated_at=NOW,
    )


# ══════════════════════════════════════════════════════════════════════════════
# 1. CreateIngestionJobsUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestCreateIngestionJobsUseCase:
    @pytest.fixture
    def use_case(self) -> CreateIngestionJobsUseCase:
        return CreateIngestionJobsUseCase(
            file_storage=AsyncMock(),
            ingestion_job_repo=AsyncMock(),
        )

    async def test_success_file(self, use_case: CreateIngestionJobsUseCase) -> None:
        use_case._file_storage.get_file_size = AsyncMock(return_value=Ok(1024))
        use_case._ingestion_job_repo.save_batch = AsyncMock(
            return_value=Ok(
                [
                    {
                        "id": "job-1",
                        "object_key": "key.pdf",
                        "original_filename": "doc.pdf",
                        "size_bytes": 1024,
                        "status": "pending",
                        "kind": "file",
                    },
                ]
            ),
        )

        result = await use_case(
            CreateIngestionJobsInput(
                items=(IngestItem(object_key="key.pdf", filename="doc.pdf"),),
            )
        )
        assert result.is_ok()
        output = result.unwrap()
        assert len(output.jobs) == 1
        assert output.jobs[0].kind == "file"
        assert output.jobs[0].status == "pending"

    async def test_success_archive(self, use_case: CreateIngestionJobsUseCase) -> None:
        use_case._file_storage.get_file_size = AsyncMock(return_value=Ok(2048))
        use_case._ingestion_job_repo.save_batch = AsyncMock(
            return_value=Ok(
                [
                    {
                        "id": "job-2",
                        "object_key": "key.zip",
                        "original_filename": "archive.zip",
                        "size_bytes": 2048,
                        "status": "pending",
                        "kind": "archive",
                    },
                ]
            ),
        )

        result = await use_case(
            CreateIngestionJobsInput(
                items=(IngestItem(object_key="key.zip", filename="archive.zip"),),
            )
        )
        assert result.is_ok()
        assert result.unwrap().jobs[0].kind == "archive"

    async def test_success_tar_gz(self, use_case: CreateIngestionJobsUseCase) -> None:
        use_case._file_storage.get_file_size = AsyncMock(return_value=Ok(4096))
        use_case._ingestion_job_repo.save_batch = AsyncMock(
            return_value=Ok(
                [
                    {
                        "id": "job-3",
                        "object_key": "key.tar.gz",
                        "original_filename": "bundle.tar.gz",
                        "size_bytes": 4096,
                        "status": "pending",
                        "kind": "archive",
                    },
                ]
            ),
        )

        result = await use_case(
            CreateIngestionJobsInput(
                items=(IngestItem(object_key="key.tar.gz", filename="bundle.tar.gz"),),
            )
        )
        assert result.is_ok()
        assert result.unwrap().jobs[0].kind == "archive"

    async def test_file_not_found(self, use_case: CreateIngestionJobsUseCase) -> None:
        use_case._file_storage.get_file_size = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        use_case._ingestion_job_repo.save_batch = AsyncMock(
            return_value=Ok(
                [
                    {
                        "id": "job-4",
                        "object_key": "missing.pdf",
                        "original_filename": "missing.pdf",
                        "size_bytes": 0,
                        "status": "failed",
                        "kind": "file",
                        "error_detail": "Object not found in storage: missing.pdf",
                    },
                ]
            ),
        )

        result = await use_case(
            CreateIngestionJobsInput(
                items=(IngestItem(object_key="missing.pdf", filename="missing.pdf"),),
            )
        )
        assert result.is_ok()
        job = result.unwrap().jobs[0]
        assert job.status == "failed"
        assert "Object not found" in job.error_detail

    async def test_storage_error(self, use_case: CreateIngestionJobsUseCase) -> None:
        use_case._file_storage.get_file_size = AsyncMock(
            return_value=Err(AppError.STORAGE_UNAVAILABLE),
        )
        use_case._ingestion_job_repo.save_batch = AsyncMock(
            return_value=Ok(
                [
                    {
                        "id": "job-5",
                        "object_key": "key.pdf",
                        "original_filename": "doc.pdf",
                        "size_bytes": 0,
                        "status": "failed",
                        "kind": "file",
                        "error_detail": "Storage error: STORAGE_UNAVAILABLE",
                    },
                ]
            ),
        )

        result = await use_case(
            CreateIngestionJobsInput(
                items=(IngestItem(object_key="key.pdf", filename="doc.pdf"),),
            )
        )
        assert result.is_ok()
        assert "STORAGE_UNAVAILABLE" in result.unwrap().jobs[0].error_detail

    async def test_no_extension(self, use_case: CreateIngestionJobsUseCase) -> None:
        use_case._file_storage.get_file_size = AsyncMock(return_value=Ok(100))
        use_case._ingestion_job_repo.save_batch = AsyncMock(
            return_value=Ok(
                [
                    {
                        "id": "job-6",
                        "object_key": "key",
                        "original_filename": "noext",
                        "size_bytes": 100,
                        "status": "pending",
                        "kind": "file",
                    },
                ]
            ),
        )

        result = await use_case(
            CreateIngestionJobsInput(
                items=(IngestItem(object_key="key", filename="noext"),),
            )
        )
        assert result.is_ok()
        assert result.unwrap().jobs[0].kind == "file"

    async def test_repo_save_error(self, use_case: CreateIngestionJobsUseCase) -> None:
        use_case._file_storage.get_file_size = AsyncMock(return_value=Ok(100))
        use_case._ingestion_job_repo.save_batch = AsyncMock(
            return_value=Err(AppError.UNAVAILABLE),
        )

        result = await use_case(
            CreateIngestionJobsInput(
                items=(IngestItem(object_key="key.pdf", filename="doc.pdf"),),
            )
        )
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ══════════════════════════════════════════════════════════════════════════════
# 2. SendChatMessageUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestSendChatMessageUseCase:
    @pytest.fixture
    def use_case(self) -> SendChatMessageUseCase:
        return SendChatMessageUseCase(
            chat_use_case=AsyncMock(),
            chat_repo=AsyncMock(),
            conversation_repo=AsyncMock(),
        )

    async def test_success_existing_conversation(self, use_case: SendChatMessageUseCase) -> None:
        use_case._chat_use_case.return_value = Ok(ChatOutput(reply="hello", route="casual"))
        use_case._chat_repo.add_message = AsyncMock(return_value=Ok(SimpleNamespace(id="msg-1")))
        use_case._chat_repo.enforce_retention = AsyncMock(return_value=Ok(None))
        use_case._conversation_repo.create = AsyncMock()

        input_dto = SendChatMessageInput(
            user_id=USER_ID,
            conversation_id=SimpleNamespace(id="conv-1"),
            message="Hello",
        )
        result = await use_case(input_dto)
        assert result.is_ok()
        output = result.unwrap()
        assert output.reply == "hello"
        assert output.route == "casual"

    async def test_success_new_conversation(self, use_case: SendChatMessageUseCase) -> None:
        created_conv = SimpleNamespace(id="conv-new")
        use_case._conversation_repo.create = AsyncMock(return_value=Ok(created_conv))
        use_case._chat_use_case.return_value = Ok(ChatOutput(reply="hi", route="casual"))
        use_case._chat_repo.add_message = AsyncMock(return_value=Ok(SimpleNamespace(id="msg-1")))
        use_case._chat_repo.enforce_retention = AsyncMock(return_value=Ok(None))

        input_dto = SendChatMessageInput(
            user_id=USER_ID,
            conversation_id=None,
            message="Hi",
        )
        result = await use_case(input_dto)

        assert result.is_ok()
        use_case._conversation_repo.create.assert_called_once_with(user_id=USER_ID)
        assert result.unwrap().conversation_id == "conv-new"

    async def test_empty_message(self, use_case: SendChatMessageUseCase) -> None:
        result = await use_case(
            SendChatMessageInput(
                user_id=USER_ID,
                message="   ",
            )
        )
        assert result.is_err()
        assert result.unwrap_err() is AppError.INVALID_INPUT

    async def test_conversation_create_error(self, use_case: SendChatMessageUseCase) -> None:
        use_case._conversation_repo.create = AsyncMock(return_value=Err(AppError.UNAVAILABLE))

        result = await use_case(
            SendChatMessageInput(
                user_id=USER_ID,
                conversation_id=None,
                message="Hi",
            )
        )
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE

    async def test_add_user_message_error(self, use_case: SendChatMessageUseCase) -> None:
        use_case._conversation_repo.create = AsyncMock(
            return_value=Ok(SimpleNamespace(id="conv-1")),
        )
        use_case._chat_repo.add_message = AsyncMock(return_value=Err(AppError.UNAVAILABLE))

        result = await use_case(
            SendChatMessageInput(
                user_id=USER_ID,
                message="Hi",
            )
        )
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE

    async def test_llm_error(self, use_case: SendChatMessageUseCase) -> None:
        use_case._conversation_repo.create = AsyncMock(
            return_value=Ok(SimpleNamespace(id="conv-1")),
        )
        use_case._chat_repo.add_message = AsyncMock(return_value=Ok(SimpleNamespace(id="msg-1")))
        use_case._chat_use_case.return_value = Err(AppError.UNAVAILABLE)

        result = await use_case(
            SendChatMessageInput(
                user_id=USER_ID,
                message="Hi",
            )
        )
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE

    async def test_add_assistant_message_error(self, use_case: SendChatMessageUseCase) -> None:
        use_case._conversation_repo.create = AsyncMock(
            return_value=Ok(SimpleNamespace(id="conv-1")),
        )
        add_msg = AsyncMock(
            side_effect=[
                Ok(SimpleNamespace(id="msg-1")),
                Err(AppError.UNAVAILABLE),
            ]
        )
        use_case._chat_repo.add_message = add_msg
        use_case._chat_use_case.return_value = Ok(ChatOutput(reply="ok", route="casual"))

        result = await use_case(
            SendChatMessageInput(
                user_id=USER_ID,
                message="Hi",
            )
        )
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE

    async def test_retention_failure_logged(self, use_case: SendChatMessageUseCase) -> None:
        use_case._conversation_repo.create = AsyncMock(
            return_value=Ok(SimpleNamespace(id="conv-1")),
        )
        use_case._chat_repo.add_message = AsyncMock(return_value=Ok(SimpleNamespace(id="msg-1")))
        use_case._chat_use_case.return_value = Ok(ChatOutput(reply="ok", route="casual"))
        use_case._chat_repo.enforce_retention = AsyncMock(return_value=Err(AppError.UNAVAILABLE))

        result = await use_case(
            SendChatMessageInput(
                user_id=USER_ID,
                message="Hi",
            )
        )
        assert result.is_ok()


# ══════════════════════════════════════════════════════════════════════════════
# 3. DailyCheckinUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestDailyCheckinUseCase:
    @pytest.fixture
    def use_case(self) -> DailyCheckinUseCase:
        return DailyCheckinUseCase(gamification_repo=AsyncMock())

    async def test_success_first_checkin(self, use_case: DailyCheckinUseCase) -> None:
        use_case._repo.get_checkin_for_date = AsyncMock(return_value=Ok(None))
        use_case._repo.get_user_state = AsyncMock(
            return_value=Ok(_make_gamification_state()),
        )
        new_state = _make_gamification_state(
            current_streak=1,
            longest_streak=1,
            total_points=10,
            last_active_date=TODAY,
        )
        checkin = DailyCheckin(id="chk-1", user_id=USER_ID, checkin_date=TODAY)
        use_case._repo.record_checkin = AsyncMock(return_value=Ok((new_state, checkin)))
        use_case._repo.has_achievement = AsyncMock(return_value=Ok(False))
        use_case._repo.list_all_achievements = AsyncMock(
            return_value=Ok(
                [
                    Achievement(id="ach-first", key="first_checkin", title="First Checkin"),
                ]
            )
        )

        result = await use_case(DailyCheckinInput(user_id=USER_ID, checkin_date=TODAY))
        assert result.is_ok()
        output = result.unwrap()
        assert output.new_achievements == ["first_checkin"]

    async def test_success_with_streak_achievement(self, use_case: DailyCheckinUseCase) -> None:
        state = _make_gamification_state(
            current_streak=2,
            last_active_date=TODAY - timedelta(days=1),
        )
        new_state = _make_gamification_state(
            current_streak=3,
            longest_streak=3,
            total_points=10,
            last_active_date=TODAY,
        )
        use_case._repo.get_checkin_for_date = AsyncMock(return_value=Ok(None))
        use_case._repo.get_user_state = AsyncMock(return_value=Ok(state))
        checkin = DailyCheckin(id="chk-2", user_id=USER_ID, checkin_date=TODAY)
        use_case._repo.record_checkin = AsyncMock(return_value=Ok((new_state, checkin)))
        use_case._repo.has_achievement = AsyncMock(
            side_effect=lambda uid, key: Ok(
                key == "first_checkin",
            )
        )
        use_case._repo.list_all_achievements = AsyncMock(
            return_value=Ok(
                [
                    Achievement(id="a3", key="streak_3", title="3-Day Streak"),
                    Achievement(id="a1", key="first_checkin", title="First Checkin"),
                ]
            )
        )

        result = await use_case(DailyCheckinInput(user_id=USER_ID, checkin_date=TODAY))
        assert result.is_ok()
        assert "streak_3" in result.unwrap().new_achievements

    async def test_already_checked_in(self, use_case: DailyCheckinUseCase) -> None:
        use_case._repo.get_checkin_for_date = AsyncMock(
            return_value=Ok(DailyCheckin(id="existing", user_id=USER_ID, checkin_date=TODAY)),
        )
        result = await use_case(DailyCheckinInput(user_id=USER_ID, checkin_date=TODAY))
        assert result.is_err()
        assert result.unwrap_err() is AppError.CONFLICT

    async def test_get_checkin_error(self, use_case: DailyCheckinUseCase) -> None:
        use_case._repo.get_checkin_for_date = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(DailyCheckinInput(user_id=USER_ID, checkin_date=TODAY))
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE

    async def test_get_state_error(self, use_case: DailyCheckinUseCase) -> None:
        use_case._repo.get_checkin_for_date = AsyncMock(return_value=Ok(None))
        use_case._repo.get_user_state = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        result = await use_case(DailyCheckinInput(user_id=USER_ID, checkin_date=TODAY))
        assert result.is_err()
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_upsert_state_error(self, use_case: DailyCheckinUseCase) -> None:
        use_case._repo.get_checkin_for_date = AsyncMock(return_value=Ok(None))
        use_case._repo.get_user_state = AsyncMock(
            return_value=Ok(_make_gamification_state()),
        )
        use_case._repo.record_checkin = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(DailyCheckinInput(user_id=USER_ID, checkin_date=TODAY))
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE

    async def test_create_checkin_error(self, use_case: DailyCheckinUseCase) -> None:
        use_case._repo.get_checkin_for_date = AsyncMock(return_value=Ok(None))
        use_case._repo.get_user_state = AsyncMock(
            return_value=Ok(_make_gamification_state()),
        )
        use_case._repo.record_checkin = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(DailyCheckinInput(user_id=USER_ID, checkin_date=TODAY))
        assert result.is_err()

    async def test_all_writes_go_through_single_record_checkin(self, use_case: DailyCheckinUseCase) -> None:
        """P2-4: the whole check-in (state + checkin row + achievements) is
        persisted through one atomic ``record_checkin`` call."""
        captured: dict[str, object] = {}
        new_state = _make_gamification_state(
            current_streak=1,
            longest_streak=1,
            total_points=10,
            last_active_date=TODAY,
        )
        checkin = DailyCheckin(id="chk-x", user_id=USER_ID, checkin_date=TODAY)
        use_case._repo.get_checkin_for_date = AsyncMock(return_value=Ok(None))
        use_case._repo.get_user_state = AsyncMock(return_value=Ok(_make_gamification_state()))
        use_case._repo.record_checkin = AsyncMock(
            side_effect=lambda s, c, ac: (
                captured.update(state=s, checkin=c, achievements=ac) or Ok((new_state, checkin))
            )
        )
        use_case._repo.has_achievement = AsyncMock(return_value=Ok(True))

        result = await use_case(DailyCheckinInput(user_id=USER_ID, checkin_date=TODAY))
        assert result.is_ok()
        assert use_case._repo.record_checkin.await_count == 1
        assert isinstance(captured["state"], UserGamification)
        assert isinstance(captured["checkin"], DailyCheckin)
        assert captured["achievements"] == []


# ══════════════════════════════════════════════════════════════════════════════
# 4. GetGamificationStateUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestGetGamificationStateUseCase:
    @pytest.fixture
    def use_case(self) -> GetGamificationStateUseCase:
        return GetGamificationStateUseCase(gamification_repo=AsyncMock())

    async def test_success(self, use_case: GetGamificationStateUseCase) -> None:
        state = _make_gamification_state()
        achievements = [Achievement(id="a1", key="first_book", title="First Book")]
        user_achievements = [UserAchievement(user_id=USER_ID, achievement_id="a1")]
        use_case._repo.get_user_state = AsyncMock(return_value=Ok(state))
        use_case._repo.list_all_achievements = AsyncMock(return_value=Ok(achievements))
        use_case._repo.list_user_achievements = AsyncMock(return_value=Ok(user_achievements))

        result = await use_case(GetGamificationStateInput(user_id=USER_ID))
        assert result.is_ok()
        output = result.unwrap()
        assert output.state == state
        assert len(output.achievements) == 1
        assert output.earned_achievement_keys == ["first_book"]

    async def test_state_error(self, use_case: GetGamificationStateUseCase) -> None:
        use_case._repo.get_user_state = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        result = await use_case(GetGamificationStateInput(user_id=USER_ID))
        assert result.is_err()
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_achievements_error(self, use_case: GetGamificationStateUseCase) -> None:
        use_case._repo.get_user_state = AsyncMock(
            return_value=Ok(_make_gamification_state()),
        )
        use_case._repo.list_all_achievements = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(GetGamificationStateInput(user_id=USER_ID))
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE

    async def test_user_achievements_error(self, use_case: GetGamificationStateUseCase) -> None:
        use_case._repo.get_user_state = AsyncMock(
            return_value=Ok(_make_gamification_state()),
        )
        use_case._repo.list_all_achievements = AsyncMock(return_value=Ok([]))
        use_case._repo.list_user_achievements = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(GetGamificationStateInput(user_id=USER_ID))
        assert result.is_err()


# ══════════════════════════════════════════════════════════════════════════════
# 5. ListCheckinsUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestListCheckinsUseCase:
    @pytest.fixture
    def use_case(self) -> ListCheckinsUseCase:
        return ListCheckinsUseCase(gamification_repo=AsyncMock())

    async def test_success(self, use_case: ListCheckinsUseCase) -> None:
        checkins = [
            DailyCheckin(id="c1", user_id=USER_ID, checkin_date=TODAY),
        ]
        use_case._repo.list_checkins = AsyncMock(return_value=Ok(checkins))
        result = await use_case(ListCheckinsInput(user_id=USER_ID))
        assert result.is_ok()
        assert result.unwrap().checkins == checkins

    async def test_empty(self, use_case: ListCheckinsUseCase) -> None:
        use_case._repo.list_checkins = AsyncMock(return_value=Ok([]))
        result = await use_case(ListCheckinsInput(user_id=USER_ID))
        assert result.is_ok()
        assert result.unwrap().checkins == []

    async def test_repo_error(self, use_case: ListCheckinsUseCase) -> None:
        use_case._repo.list_checkins = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(ListCheckinsInput(user_id=USER_ID))
        assert result.is_err()


# ══════════════════════════════════════════════════════════════════════════════
# 6. ReportContentUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestReportContentUseCase:
    @pytest.fixture
    def use_case(self) -> ReportContentUseCase:
        return ReportContentUseCase(content_report_repo=AsyncMock())

    async def test_success(self, use_case: ReportContentUseCase) -> None:
        use_case._repo.create = AsyncMock(
            return_value=Ok(ContentReport(id="r1", book_id=1, reason="spam")),
        )
        result = await use_case(ReportContentInput(book_id=1, reason="spam"))
        assert result.is_ok()
        assert result.unwrap().report.id == "r1"

    async def test_empty_reason(self, use_case: ReportContentUseCase) -> None:
        result = await use_case(ReportContentInput(book_id=1, reason=""))
        assert result.is_err()
        assert result.unwrap_err() is AppError.INVALID_INPUT

    async def test_repo_error(self, use_case: ReportContentUseCase) -> None:
        use_case._repo.create = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(ReportContentInput(book_id=1, reason="spam"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ══════════════════════════════════════════════════════════════════════════════
# 7. ReportReviewUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestReportReviewUseCase:
    @pytest.fixture
    def use_case(self) -> ReportReviewUseCase:
        return ReportReviewUseCase(
            content_report_repo=AsyncMock(),
            review_repo=AsyncMock(),
        )

    async def test_success(self, use_case: ReportReviewUseCase) -> None:
        use_case._review_repo.get_review = AsyncMock(return_value=Ok(SimpleNamespace(id="rev-1")))
        use_case._content_report_repo.create = AsyncMock(
            return_value=Ok(ContentReport(id="r1", reason="spam", target_type="review")),
        )
        result = await use_case(ReportReviewInput(review_id="rev-1", reason="spam"))
        assert result.is_ok()
        assert result.unwrap().report.id == "r1"

    async def test_empty_reason(self, use_case: ReportReviewUseCase) -> None:
        result = await use_case(ReportReviewInput(review_id="rev-1", reason=""))
        assert result.is_err()
        assert result.unwrap_err() is AppError.INVALID_INPUT

    async def test_review_not_found(self, use_case: ReportReviewUseCase) -> None:
        use_case._review_repo.get_review = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        result = await use_case(ReportReviewInput(review_id="rev-1", reason="spam"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_create_report_error(self, use_case: ReportReviewUseCase) -> None:
        use_case._review_repo.get_review = AsyncMock(return_value=Ok(SimpleNamespace(id="rev-1")))
        use_case._content_report_repo.create = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(ReportReviewInput(review_id="rev-1", reason="spam"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE

    async def test_review_repo_error(self, use_case: ReportReviewUseCase) -> None:
        use_case._review_repo.get_review = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(ReportReviewInput(review_id="rev-1", reason="spam"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ══════════════════════════════════════════════════════════════════════════════
# 8. ResolveContentReportUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestResolveContentReportUseCase:
    @pytest.fixture
    def use_case(self) -> ResolveContentReportUseCase:
        return ResolveContentReportUseCase(content_report_repo=AsyncMock())

    async def test_resolve(self, use_case: ResolveContentReportUseCase) -> None:
        report = ContentReport(id="r1", book_id=1, status="open")
        resolved = report.resolve(resolved_by="admin")
        use_case._repo.get_by_id = AsyncMock(return_value=Ok(report))
        use_case._repo.update = AsyncMock(return_value=Ok(resolved))

        result = await use_case(ResolveContentReportInput(report_id="r1", resolved_by="admin"))
        assert result.is_ok()
        assert result.unwrap().report.status == "resolved"

    async def test_takedown(self, use_case: ResolveContentReportUseCase) -> None:
        report = ContentReport(id="r1", book_id=1, status="open")
        use_case._repo.get_by_id = AsyncMock(return_value=Ok(report))
        use_case._repo.update = AsyncMock(side_effect=lambda r: Ok(r))

        result = await use_case(
            ResolveContentReportInput(
                report_id="r1",
                resolved_by="admin",
                action="taken_down",
            )
        )
        assert result.is_ok()
        assert result.unwrap().report.status == "taken_down"

    async def test_dismiss(self, use_case: ResolveContentReportUseCase) -> None:
        report = ContentReport(id="r1", book_id=1, status="open")
        use_case._repo.get_by_id = AsyncMock(return_value=Ok(report))
        use_case._repo.update = AsyncMock(side_effect=lambda r: Ok(r))

        result = await use_case(
            ResolveContentReportInput(
                report_id="r1",
                resolved_by="admin",
                action="dismissed",
            )
        )
        assert result.is_ok()
        assert result.unwrap().report.status == "dismissed"

    async def test_not_found(self, use_case: ResolveContentReportUseCase) -> None:
        use_case._repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        result = await use_case(ResolveContentReportInput(report_id="missing", resolved_by="admin"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_already_closed(self, use_case: ResolveContentReportUseCase) -> None:
        report = ContentReport(id="r1", book_id=1, status="resolved")
        use_case._repo.get_by_id = AsyncMock(return_value=Ok(report))
        result = await use_case(ResolveContentReportInput(report_id="r1", resolved_by="admin"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.CONFLICT

    async def test_update_error(self, use_case: ResolveContentReportUseCase) -> None:
        report = ContentReport(id="r1", book_id=1, status="open")
        use_case._repo.get_by_id = AsyncMock(return_value=Ok(report))
        use_case._repo.update = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(ResolveContentReportInput(report_id="r1", resolved_by="admin"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ══════════════════════════════════════════════════════════════════════════════
# 9. ListMyReportsUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestListMyReportsUseCase:
    @pytest.fixture
    def use_case(self) -> ListMyReportsUseCase:
        return ListMyReportsUseCase(content_report_repo=AsyncMock())

    async def test_success(self, use_case: ListMyReportsUseCase) -> None:
        reports = [ContentReport(id="r1", book_id=1, reason="spam")]
        use_case._repo.list_by_reporter = AsyncMock(return_value=Ok(reports))
        result = await use_case(ListMyReportsInput(user_id=USER_ID))
        assert result.is_ok()
        assert result.unwrap().reports == reports

    async def test_empty(self, use_case: ListMyReportsUseCase) -> None:
        use_case._repo.list_by_reporter = AsyncMock(return_value=Ok([]))
        result = await use_case(ListMyReportsInput(user_id=USER_ID))
        assert result.is_ok()
        assert result.unwrap().reports == []

    async def test_repo_error(self, use_case: ListMyReportsUseCase) -> None:
        use_case._repo.list_by_reporter = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(ListMyReportsInput(user_id=USER_ID))
        assert result.is_err()


# ══════════════════════════════════════════════════════════════════════════════
# 10. Domain/entities/gamification.py — entity tests
# ══════════════════════════════════════════════════════════════════════════════


class TestUserGamification:
    def test_initial_state(self) -> None:
        state = UserGamification(user_id=USER_ID)
        assert state.current_streak == 0
        assert state.longest_streak == 0
        assert state.total_points == 0
        assert state.last_active_date is None

    def test_with_checkin_first_time(self) -> None:
        state = UserGamification(user_id=USER_ID)
        new = state.with_checkin(checkin_date=TODAY)
        assert new.current_streak == 1
        assert new.longest_streak == 1
        assert new.total_points == 10
        assert new.last_active_date == TODAY

    def test_with_checkin_consecutive(self) -> None:
        state = UserGamification(
            user_id=USER_ID,
            current_streak=5,
            longest_streak=5,
            total_points=50,
            last_active_date=TODAY - timedelta(days=1),
        )
        new = state.with_checkin(checkin_date=TODAY)
        assert new.current_streak == 6
        assert new.longest_streak == 6
        assert new.total_points == 60

    def test_with_checkin_same_day(self) -> None:
        state = UserGamification(
            user_id=USER_ID,
            current_streak=5,
            longest_streak=5,
            total_points=50,
            last_active_date=TODAY,
        )
        new = state.with_checkin(checkin_date=TODAY)
        assert new.current_streak == 5
        assert new.total_points == 60

    def test_with_checkin_broken_streak(self) -> None:
        state = UserGamification(
            user_id=USER_ID,
            current_streak=5,
            longest_streak=5,
            total_points=50,
            last_active_date=TODAY - timedelta(days=3),
        )
        new = state.with_checkin(checkin_date=TODAY)
        assert new.current_streak == 1
        assert new.longest_streak == 5
        assert new.total_points == 60

    def test_with_checkin_custom_points(self) -> None:
        state = UserGamification(user_id=USER_ID)
        new = state.with_checkin(checkin_date=TODAY, points=20)
        assert new.total_points == 20

    def test_daily_checkin_entity(self) -> None:
        c = DailyCheckin(id="c1", user_id=USER_ID, checkin_date=TODAY, points_earned=10)
        assert c.id == "c1"
        assert c.user_id == USER_ID
        assert c.checkin_date == TODAY
        assert c.points_earned == 10

    def test_achievement_entity(self) -> None:
        a = Achievement(id="a1", key="streak_7", title="7-Day Streak", points=50)
        assert a.id == "a1"
        assert a.key == "streak_7"
        assert a.points == 50

    def test_user_achievement_entity(self) -> None:
        ua = UserAchievement(user_id=USER_ID, achievement_id="a1")
        assert ua.user_id == USER_ID
        assert ua.achievement_id == "a1"


# ══════════════════════════════════════════════════════════════════════════════
# 11. ConfirmEmailChangeUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestConfirmEmailChangeUseCase:
    @pytest.fixture
    def use_case(self) -> ConfirmEmailChangeUseCase:
        return ConfirmEmailChangeUseCase(user_repo=AsyncMock())

    async def test_success(self, use_case: ConfirmEmailChangeUseCase) -> None:
        user = _make_user(
            pending_email="new@example.com",
            pending_email_code="123456",
            pending_email_code_expires_at=utc_now() + timedelta(hours=1),
        )
        use_case._user_repo.get_by_id = AsyncMock(return_value=Ok(user))
        use_case._user_repo.save = AsyncMock(return_value=Ok(None))

        result = await use_case(ConfirmEmailChangeInput(user_id=USER_ID, code="123456"))
        assert result.is_ok()
        assert result.unwrap().email == "new@example.com"

    async def test_user_not_found(self, use_case: ConfirmEmailChangeUseCase) -> None:
        use_case._user_repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        result = await use_case(ConfirmEmailChangeInput(user_id=USER_ID, code="123456"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_no_pending_email(self, use_case: ConfirmEmailChangeUseCase) -> None:
        user = _make_user()
        use_case._user_repo.get_by_id = AsyncMock(return_value=Ok(user))
        result = await use_case(ConfirmEmailChangeInput(user_id=USER_ID, code="123456"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.INVALID_INPUT

    async def test_wrong_code(self, use_case: ConfirmEmailChangeUseCase) -> None:
        user = _make_user(
            pending_email="new@example.com",
            pending_email_code="123456",
            pending_email_code_expires_at=utc_now() + timedelta(hours=1),
        )
        use_case._user_repo.get_by_id = AsyncMock(return_value=Ok(user))
        result = await use_case(ConfirmEmailChangeInput(user_id=USER_ID, code="wrong"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.VERIFICATION_CODE_INVALID

    async def test_expired_code(self, use_case: ConfirmEmailChangeUseCase) -> None:
        user = _make_user(
            pending_email="new@example.com",
            pending_email_code="123456",
            pending_email_code_expires_at=utc_now() - timedelta(hours=1),
        )
        use_case._user_repo.get_by_id = AsyncMock(return_value=Ok(user))
        result = await use_case(ConfirmEmailChangeInput(user_id=USER_ID, code="123456"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.TOKEN_EXPIRED

    async def test_save_error(self, use_case: ConfirmEmailChangeUseCase) -> None:
        user = _make_user(
            pending_email="new@example.com",
            pending_email_code="123456",
            pending_email_code_expires_at=utc_now() + timedelta(hours=1),
        )
        use_case._user_repo.get_by_id = AsyncMock(return_value=Ok(user))
        use_case._user_repo.save = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(ConfirmEmailChangeInput(user_id=USER_ID, code="123456"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ══════════════════════════════════════════════════════════════════════════════
# 12. ListRolesUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestListRolesUseCase:
    @pytest.fixture
    def use_case(self) -> ListRolesUseCase:
        return ListRolesUseCase(role_repo=AsyncMock())

    async def test_success(self, use_case: ListRolesUseCase) -> None:
        roles = [SimpleNamespace(id=1, name="Admin")]
        use_case._role_repo.get_all = AsyncMock(return_value=Ok(roles))
        result = await use_case(ListRolesInput())
        assert result.is_ok()
        assert result.unwrap().roles == roles

    async def test_error(self, use_case: ListRolesUseCase) -> None:
        use_case._role_repo.get_all = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(ListRolesInput())
        assert result.is_err()


# ══════════════════════════════════════════════════════════════════════════════
# 13. CheckPermissionUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestCheckPermissionUseCase:
    @pytest.fixture
    def use_case(self) -> CheckPermissionUseCase:
        return CheckPermissionUseCase(permission_service=AsyncMock(spec=PermissionService))

    async def test_allowed(self, use_case: CheckPermissionUseCase) -> None:
        use_case._permission_service.has_permission = AsyncMock(return_value=Ok(True))
        result = await use_case(CheckPermissionInput(user_id=USER_ID, permission_code="book.upload"))
        assert result.is_ok()
        assert result.unwrap().has_permission is True

    async def test_denied(self, use_case: CheckPermissionUseCase) -> None:
        use_case._permission_service.has_permission = AsyncMock(return_value=Ok(False))
        result = await use_case(CheckPermissionInput(user_id=USER_ID, permission_code="book.upload"))
        assert result.is_ok()
        assert result.unwrap().has_permission is False

    async def test_error(self, use_case: CheckPermissionUseCase) -> None:
        use_case._permission_service.has_permission = AsyncMock(
            return_value=Err(AppError.UNAVAILABLE),
        )
        result = await use_case(CheckPermissionInput(user_id=USER_ID, permission_code="book.upload"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ══════════════════════════════════════════════════════════════════════════════
# 14. AssignRoleUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestAssignRoleUseCase:
    @pytest.fixture
    def use_case(self) -> AssignRoleUseCase:
        return AssignRoleUseCase(role_repo=AsyncMock())

    async def test_success(self, use_case: AssignRoleUseCase) -> None:
        role_id = RoleId(1)
        use_case._role_repo.get_by_id = AsyncMock(
            return_value=Ok(SimpleNamespace(id=1, name="Admin")),
        )
        use_case._role_repo.assign_role_to_user = AsyncMock(return_value=Ok(None))
        result = await use_case(AssignRoleInput(user_id=USER_ID, role_id=role_id))
        assert result.is_ok()
        assert result.unwrap().was_assigned is True

    async def test_role_not_found(self, use_case: AssignRoleUseCase) -> None:
        role_id = RoleId(999)
        use_case._role_repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        result = await use_case(AssignRoleInput(user_id=USER_ID, role_id=role_id))
        assert result.is_err()
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_get_role_error(self, use_case: AssignRoleUseCase) -> None:
        role_id = RoleId(1)
        use_case._role_repo.get_by_id = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(AssignRoleInput(user_id=USER_ID, role_id=role_id))
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE

    async def test_assign_error(self, use_case: AssignRoleUseCase) -> None:
        role_id = RoleId(1)
        use_case._role_repo.get_by_id = AsyncMock(
            return_value=Ok(SimpleNamespace(id=1, name="Admin")),
        )
        use_case._role_repo.assign_role_to_user = AsyncMock(
            return_value=Err(AppError.UNAVAILABLE),
        )
        result = await use_case(AssignRoleInput(user_id=USER_ID, role_id=role_id))
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ══════════════════════════════════════════════════════════════════════════════
# 15. RevokeRoleUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestRevokeRoleUseCase:
    @pytest.fixture
    def use_case(self) -> RevokeRoleUseCase:
        return RevokeRoleUseCase(role_repo=AsyncMock())

    async def test_success(self, use_case: RevokeRoleUseCase) -> None:
        role_id = RoleId(1)
        use_case._role_repo.get_by_id = AsyncMock(
            return_value=Ok(SimpleNamespace(id=1, name="Admin")),
        )
        use_case._role_repo.revoke_role_from_user = AsyncMock(return_value=Ok(None))
        result = await use_case(RevokeRoleInput(user_id=USER_ID, role_id=role_id))
        assert result.is_ok()
        assert result.unwrap().was_revoked is True

    async def test_role_not_found(self, use_case: RevokeRoleUseCase) -> None:
        role_id = RoleId(999)
        use_case._role_repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        result = await use_case(RevokeRoleInput(user_id=USER_ID, role_id=role_id))
        assert result.is_err()
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_revoke_error(self, use_case: RevokeRoleUseCase) -> None:
        role_id = RoleId(1)
        use_case._role_repo.get_by_id = AsyncMock(
            return_value=Ok(SimpleNamespace(id=1, name="Admin")),
        )
        use_case._role_repo.revoke_role_from_user = AsyncMock(
            return_value=Err(AppError.UNAVAILABLE),
        )
        result = await use_case(RevokeRoleInput(user_id=USER_ID, role_id=role_id))
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ══════════════════════════════════════════════════════════════════════════════
# 16. PermissionService
# ══════════════════════════════════════════════════════════════════════════════


class TestPermissionService:
    @pytest.fixture
    def service(self) -> PermissionService:
        return PermissionService(role_repo=AsyncMock())

    async def test_has_permission_true(self, service: PermissionService) -> None:
        service._role_repo.get_user_permissions = AsyncMock(
            return_value=Ok(["book.upload", "book.search"]),
        )
        result = await service.has_permission(USER_ID, "book.upload")
        assert result.is_ok()
        assert result.unwrap() is True

    async def test_has_permission_false(self, service: PermissionService) -> None:
        service._role_repo.get_user_permissions = AsyncMock(
            return_value=Ok(["book.search"]),
        )
        result = await service.has_permission(USER_ID, "book.upload")
        assert result.is_ok()
        assert result.unwrap() is False

    async def test_has_permission_empty(self, service: PermissionService) -> None:
        service._role_repo.get_user_permissions = AsyncMock(return_value=Ok([]))
        result = await service.has_permission(USER_ID, "book.upload")
        assert result.is_ok()
        assert result.unwrap() is False

    async def test_has_permission_error(self, service: PermissionService) -> None:
        service._role_repo.get_user_permissions = AsyncMock(
            return_value=Err(AppError.UNAVAILABLE),
        )
        result = await service.has_permission(USER_ID, "book.upload")
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE

    async def test_get_permissions(self, service: PermissionService) -> None:
        codes = ["book.upload", "book.search"]
        service._role_repo.get_user_permissions = AsyncMock(return_value=Ok(codes))
        result = await service.get_permissions(USER_ID)
        assert result.is_ok()
        assert result.unwrap() == codes

    async def test_get_permissions_error(self, service: PermissionService) -> None:
        service._role_repo.get_user_permissions = AsyncMock(
            return_value=Err(AppError.NOT_FOUND),
        )
        result = await service.get_permissions(USER_ID)
        assert result.is_err()


# ══════════════════════════════════════════════════════════════════════════════
# 17. RequestAccountDeletionUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestRequestAccountDeletionUseCase:
    @pytest.fixture
    def use_case(self) -> RequestAccountDeletionUseCase:
        return RequestAccountDeletionUseCase(user_repo=AsyncMock())

    async def test_success(self, use_case: RequestAccountDeletionUseCase) -> None:
        user = _make_user()
        use_case._user_repo.get_by_id = AsyncMock(return_value=Ok(user))
        use_case._user_repo.save = AsyncMock(return_value=Ok(None))
        result = await use_case(RequestAccountDeletionInput(user_id=USER_ID))
        assert result.is_ok()
        assert "30 days" in result.unwrap().message

    async def test_user_not_found(self, use_case: RequestAccountDeletionUseCase) -> None:
        use_case._user_repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        result = await use_case(RequestAccountDeletionInput(user_id=USER_ID))
        assert result.is_err()
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_already_pending(self, use_case: RequestAccountDeletionUseCase) -> None:
        user = _make_user(status=UserStatus.PENDING_DELETION)
        use_case._user_repo.get_by_id = AsyncMock(return_value=Ok(user))
        result = await use_case(RequestAccountDeletionInput(user_id=USER_ID))
        assert result.is_ok()
        assert "already in progress" in result.unwrap().message

    async def test_banned_user(self, use_case: RequestAccountDeletionUseCase) -> None:
        user = _make_user(status=UserStatus.BANNED)
        use_case._user_repo.get_by_id = AsyncMock(return_value=Ok(user))
        result = await use_case(RequestAccountDeletionInput(user_id=USER_ID))
        assert result.is_err()
        assert result.unwrap_err() is AppError.FORBIDDEN

    async def test_save_error(self, use_case: RequestAccountDeletionUseCase) -> None:
        user = _make_user()
        use_case._user_repo.get_by_id = AsyncMock(return_value=Ok(user))
        use_case._user_repo.save = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(RequestAccountDeletionInput(user_id=USER_ID))
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ══════════════════════════════════════════════════════════════════════════════
# 18. RestoreAccountUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestRestoreAccountUseCase:
    @pytest.fixture
    def use_case(self) -> RestoreAccountUseCase:
        return RestoreAccountUseCase(user_repo=AsyncMock())

    async def test_success(self, use_case: RestoreAccountUseCase) -> None:
        user = _make_user(status=UserStatus.PENDING_DELETION)
        use_case._user_repo.get_by_id = AsyncMock(return_value=Ok(user))
        use_case._user_repo.save = AsyncMock(return_value=Ok(None))
        result = await use_case(RestoreAccountInput(user_id=USER_ID))
        assert result.is_ok()
        assert "restored" in result.unwrap().message

    async def test_user_not_found(self, use_case: RestoreAccountUseCase) -> None:
        use_case._user_repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        result = await use_case(RestoreAccountInput(user_id=USER_ID))
        assert result.is_err()
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_not_pending_deletion(self, use_case: RestoreAccountUseCase) -> None:
        user = _make_user(status=UserStatus.ACTIVE)
        use_case._user_repo.get_by_id = AsyncMock(return_value=Ok(user))
        result = await use_case(RestoreAccountInput(user_id=USER_ID))
        assert result.is_err()
        assert result.unwrap_err() is AppError.INVALID_INPUT

    async def test_save_error(self, use_case: RestoreAccountUseCase) -> None:
        user = _make_user(status=UserStatus.PENDING_DELETION)
        use_case._user_repo.get_by_id = AsyncMock(return_value=Ok(user))
        use_case._user_repo.save = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(RestoreAccountInput(user_id=USER_ID))
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ══════════════════════════════════════════════════════════════════════════════
# 19. SendVerificationEmailUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestSendVerificationEmailUseCase:
    @pytest.fixture
    def use_case(self) -> SendVerificationEmailUseCase:
        return SendVerificationEmailUseCase(
            user_repo=AsyncMock(),
            email_port=AsyncMock(),
            token_store=AsyncMock(),
            verification_ttl_minutes=10,
        )

    async def test_success(self, use_case: SendVerificationEmailUseCase) -> None:
        user = _make_user(email="test@example.com", email_verified=False)
        use_case._user_repo.get_by_email = AsyncMock(return_value=Ok(user))
        use_case._token_store.setex = AsyncMock(return_value=None)
        use_case._email_port.send_verification_code = AsyncMock(return_value=None)

        result = await use_case(SendVerificationEmailInput(email="test@example.com"))
        assert result.is_ok()
        assert "test@example.com" in result.unwrap().message

    async def test_user_not_found_returns_ok(self, use_case: SendVerificationEmailUseCase) -> None:
        use_case._user_repo.get_by_email = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        result = await use_case(SendVerificationEmailInput(email="unknown@example.com"))
        assert result.is_ok()
        assert "If the email exists" in result.unwrap().message

    async def test_email_already_verified(self, use_case: SendVerificationEmailUseCase) -> None:
        user = _make_user(email="test@example.com", email_verified=True)
        use_case._user_repo.get_by_email = AsyncMock(return_value=Ok(user))
        result = await use_case(SendVerificationEmailInput(email="test@example.com"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.EMAIL_ALREADY_VERIFIED

    async def test_email_send_failure(self, use_case: SendVerificationEmailUseCase) -> None:
        user = _make_user(email="test@example.com", email_verified=False)
        use_case._user_repo.get_by_email = AsyncMock(return_value=Ok(user))
        use_case._token_store.setex = AsyncMock(return_value=None)
        use_case._email_port.send_verification_code = AsyncMock(
            side_effect=Exception("SMTP error"),
        )

        result = await use_case(SendVerificationEmailInput(email="test@example.com"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ══════════════════════════════════════════════════════════════════════════════
# 20. Verify2faUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestVerify2faUseCase:
    @pytest.fixture
    def use_case(self) -> Verify2faUseCase:
        encryptor = Mock()
        encryptor.decrypt = Mock(return_value="JBSWY3DPEHPK3PXP")
        return Verify2faUseCase(totp_repo=AsyncMock(), encryptor=encryptor)

    async def test_success(self, use_case: Verify2faUseCase) -> None:
        totp = UserTotp.new(user_id=USER_ID, secret_encrypted="encrypted_secret")
        use_case._totp_repo.get_by_user_id = AsyncMock(return_value=Ok(totp))
        use_case._totp_repo.save = AsyncMock(return_value=Ok(None))

        with patch("pyotp.TOTP") as mock_totp:
            mock_instance = AsyncMock()
            mock_instance.verify = lambda code, valid_window=1: True
            mock_totp.return_value = mock_instance

            result = await use_case(Verify2faInput(user_id=USER_ID, code="123456"))
        assert result.is_ok()
        assert "enabled" in result.unwrap().message

    async def test_wrong_code(self, use_case: Verify2faUseCase) -> None:
        totp = UserTotp.new(user_id=USER_ID, secret_encrypted="encrypted_secret")
        use_case._totp_repo.get_by_user_id = AsyncMock(return_value=Ok(totp))

        with patch("pyotp.TOTP") as mock_totp:
            mock_instance = AsyncMock()
            mock_instance.verify = lambda code, valid_window=1: False
            mock_totp.return_value = mock_instance

            result = await use_case(Verify2faInput(user_id=USER_ID, code="000000"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.VERIFICATION_CODE_INVALID

    async def test_totp_not_found(self, use_case: Verify2faUseCase) -> None:
        use_case._totp_repo.get_by_user_id = AsyncMock(return_value=Ok(None))
        result = await use_case(Verify2faInput(user_id=USER_ID, code="123456"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_totp_get_error(self, use_case: Verify2faUseCase) -> None:
        use_case._totp_repo.get_by_user_id = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(Verify2faInput(user_id=USER_ID, code="123456"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE

    async def test_already_enabled(self, use_case: Verify2faUseCase) -> None:
        totp = UserTotp(
            user_id=USER_ID,
            secret_encrypted="encrypted_secret",
            enabled=True,
            confirmed_at=NOW,
        )
        use_case._totp_repo.get_by_user_id = AsyncMock(return_value=Ok(totp))
        result = await use_case(Verify2faInput(user_id=USER_ID, code="123456"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.CONFLICT

    async def test_save_error(self, use_case: Verify2faUseCase) -> None:
        totp = UserTotp.new(user_id=USER_ID, secret_encrypted="encrypted_secret")
        use_case._totp_repo.get_by_user_id = AsyncMock(return_value=Ok(totp))
        use_case._totp_repo.save = AsyncMock(return_value=Err(AppError.UNAVAILABLE))

        with patch("pyotp.TOTP") as mock_totp:
            mock_instance = AsyncMock()
            mock_instance.verify = lambda code, valid_window=1: True
            mock_totp.return_value = mock_instance

            result = await use_case(Verify2faInput(user_id=USER_ID, code="123456"))
        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE
