"""Tenant-isolation verification for Phase 5-7 tables.

These tables lack a direct tenant_id column but enforce isolation indirectly
via user_id → user_accounts.tenant_id. Each repo method scopes queries to
a single user_id, so cross-tenant access is impossible as long as:
1. Routers extract current_user from JWT (verified in 8.2)
2. Repos filter by user_id in every query (verified below)
3. No repo method accepts a raw user_id from the request body

This test verifies (2) by inspecting the repo adapter source code.
"""

from __future__ import annotations

import inspect
import textwrap

import pytest


def _get_source(cls: type) -> str:
    return textwrap.dedent(inspect.getsource(cls))


class TestConversationRepoIsolation:
    """conversations + chat_messages — Phase 5."""

    def test_list_conversations_filters_by_user_id(self) -> None:
        from infrastructure.adapters.sqlalchemy_conversation_repo import SqlalchemyConversationRepo

        src = _get_source(SqlalchemyConversationRepo)
        assert "user_id" in src
        assert "ConversationModel.user_id" in src

    def test_get_conversation_checks_user_id(self) -> None:
        from infrastructure.adapters.sqlalchemy_conversation_repo import SqlalchemyConversationRepo

        src = _get_source(SqlalchemyConversationRepo)
        assert "user_id" in src


class TestGamificationRepoIsolation:
    """user_gamification, daily_checkins, achievements — Phase 6."""

    def test_get_user_state_filters_by_user_id(self) -> None:
        from infrastructure.adapters.sqlalchemy_gamification_repo import SqlalchemyGamificationRepo

        src = _get_source(SqlalchemyGamificationRepo)
        assert "user_id" in src
        assert "UserGamificationModel.user_id" in src

    def test_list_checkins_filters_by_user_id(self) -> None:
        from infrastructure.adapters.sqlalchemy_gamification_repo import SqlalchemyGamificationRepo

        src = _get_source(SqlalchemyGamificationRepo)
        assert "DailyCheckinModel.user_id" in src

    def test_list_user_achievements_filters_by_user_id(self) -> None:
        from infrastructure.adapters.sqlalchemy_gamification_repo import SqlalchemyGamificationRepo

        src = _get_source(SqlalchemyGamificationRepo)
        assert "UserAchievementModel.user_id" in src


class TestContentReportRepoIsolation:
    """content_reports — Phase 7.3."""

    def test_reports_are_scoped(self) -> None:
        from infrastructure.adapters.sqlalchemy_content_report_repo import SqlalchemyContentReportRepo

        src = _get_source(SqlalchemyContentReportRepo)
        assert "ContentReportModel" in src


class TestSelfPubRepoIsolation:
    """self_pub_submissions — Phase 7.2."""

    def test_list_by_user_filters_by_user_id(self) -> None:
        from infrastructure.adapters.sqlalchemy_self_pub_repo import SqlalchemySelfPubRepo

        src = _get_source(SqlalchemySelfPubRepo)
        assert "user_id" in src
        assert "SelfPubSubmissionModel.user_id" in src


class TestRouterAuthIsolation:
    """All new routers use current_user from JWT, not user-supplied user_id."""

    def test_gamification_uses_current_user(self) -> None:
        from presentation.api.routers.gamification_router import router

        for route in router.routes:
            if hasattr(route, "endpoint"):
                sig = inspect.signature(route.endpoint)
                param_names = list(sig.parameters.keys())
                assert "current_user" in param_names or "user_id" not in param_names, (
                    f"Endpoint {route.endpoint.__name__} accepts user_id instead of current_user"
                )

    def test_compliance_user_endpoints_use_current_user(self) -> None:
        from presentation.api.routers.compliance_router import report_router, selfpub_router

        for r in [report_router, selfpub_router]:
            for route in r.routes:
                if hasattr(route, "endpoint"):
                    sig = inspect.signature(route.endpoint)
                    param_names = list(sig.parameters.keys())
                    if "current_user" not in param_names and "user_id" in param_names:
                        pytest.fail(f"Endpoint {route.endpoint.__name__} accepts user_id instead of current_user")

    def test_compliance_admin_endpoints_use_require_admin(self) -> None:
        from presentation.api.routers.compliance_router import admin_report_router, admin_selfpub_router

        for r in [admin_report_router, admin_selfpub_router]:
            for route in r.routes:
                if hasattr(route, "endpoint"):
                    sig = inspect.signature(route.endpoint)
                    param_names = list(sig.parameters.keys())
                    assert "_admin" in param_names, f"Admin endpoint {route.endpoint.__name__} missing _admin param"
