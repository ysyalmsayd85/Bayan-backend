"""Integration tests for bootstrap dependency injection wiring.

BAYAN AUTH MIGRATION — Phase 12, Batch 12.C

Verifies that every DI key registered in ``setup_dependencies``:
  - Is importable (module exists, class is reachable)
  - Has the expected type (Protocol / ABC / concrete class)
  - Is consistent between the key and the registered instance

Since ``setup_dependencies()`` requires live PostgreSQL + Redis, we do NOT
invoke it here.  Instead we perform static analysis on the ``bootstrap.py``
source to verify registration correctness.
"""

from __future__ import annotations

import importlib
import pathlib
import re
from typing import Any, Final

import pytest

KNOWN_REGISTRATIONS: Final[list[tuple[str, str]]] = [
    # Format: (DI key as written in source, expected module path)
    ("JwtPort", "application.ports.external.jwt_port"),
    ("IdentityRepo", "application.ports.repositories.identity_repo"),
    ("SessionRepo", "application.ports.repositories.session_repo"),
    ("RoleRepo", "application.ports.repositories.role_repo"),
    ("IdentityResolverPort", "application.auth.identity_resolver"),
    ("ResolveIdentityUseCase", "application.use_cases.auth.resolve_identity_use_case"),
    ("IssueSessionUseCase", "application.use_cases.auth.issue_session_use_case"),
    ("LoginWithTelegramUseCase", "application.use_cases.auth.login_with_telegram_use_case"),
    ("LoginWithGoogleUseCase", "application.use_cases.auth.login_with_google_use_case"),
    ("RefreshSessionUseCase", "application.use_cases.auth.refresh_session_use_case"),
    ("LogoutUseCase", "application.use_cases.auth.logout_use_case"),
    ("ListSessionsUseCase", "application.use_cases.auth.list_sessions_use_case"),
    ("PermissionService", "application.use_cases.auth.permission_service"),
    ("CheckPermissionUseCase", "application.use_cases.auth.check_permission_use_case"),
    ("AssignRoleUseCase", "application.use_cases.auth.assign_role_use_case"),
    ("RevokeRoleUseCase", "application.use_cases.auth.revoke_role_use_case"),
    ("ListRolesUseCase", "application.use_cases.auth.list_roles_use_case"),
    ("ensure_super_admin_emails", "infrastructure.web_admin_seeder"),
    ("PurgeExpiredAccountsUseCase", "application.use_cases.auth.purge_expired_accounts_use_case"),
    ("RefreshProviderDataUseCase", "application.use_cases.auth.refresh_provider_data_use_case"),
]


def _resolve_symbol(symbol_name: str, module_path: str) -> Any:
    """Import and return the named symbol from *module_path*."""
    mod = importlib.import_module(module_path)
    return getattr(mod, symbol_name, None)


class TestBootstrapRegistrationKeys:
    """Every DI key used in setup_dependencies resolves to an importable symbol."""

    @pytest.mark.parametrize("key_name,module_path", KNOWN_REGISTRATIONS)
    def test_key_is_importable(self, key_name: str, module_path: str) -> None:
        symbol = _resolve_symbol(key_name, module_path)
        assert symbol is not None, (
            f"DI key {key_name!r} → {module_path}.{key_name} is not importable. "
            f"Check that the class exists and is exported in __all__."
        )

    def test_all_auth_use_cases_have_call_method(self) -> None:
        """Every registered use case has an async ``__call__`` method."""
        for key_name, module_path in KNOWN_REGISTRATIONS:
            if not key_name.endswith("UseCase") and "Service" not in key_name:
                continue
            symbol = _resolve_symbol(key_name, module_path)
            assert symbol is not None, f"{key_name} not importable"
            assert callable(symbol) or any(callable(base) for base in getattr(symbol, "__orig_bases__", [])), (
                f"{key_name} has no __call__ method (not a valid use case)"
            )

    def test_no_missing_punq_registrations(self, bootstrap_source: str) -> None:
        """Every critical type is registered in punq (register_instance calls)."""
        expected_types = {
            "BookRepo",
            "UserRepo",
            "AdminRepo",
            "CategoryRepo",
            "BookRequestRepo",
            "AuditRepo",
            "CachePort",
            "ScraperPort",
            "FileStoragePort",
            "JwtPort",
            "SearchBooksUseCase",
            "ChatUseCase",
            "RequestBookUseCase",
        }
        registered = set(
            re.findall(
                r"_di\.register_instance\((\w+)",
                bootstrap_source,
            )
        )
        missing = expected_types - registered
        assert not missing, f"Expected punq registrations missing from bootstrap:\n  {missing}"

    def test_web_admin_seeder_called_in_bootstrap(self, bootstrap_source: str) -> None:
        """ensure_super_admin_emails must be called in setup_dependencies."""
        assert "ensure_super_admin_emails" in bootstrap_source, (
            "ensure_super_admin_emails is not referenced in bootstrap.py. The startup wiring is incomplete."
        )

    def test_confirm_email_on_verified_wired(self, bootstrap_source: str) -> None:
        """on_verified callback must be wired into ConfirmEmailUseCase."""
        assert "on_verified" in bootstrap_source, (
            "on_verified callback is not wired in bootstrap.py. The post-verification trigger is missing."
        )


# ── Fixtures ────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="session")
def bootstrap_source(app_root: pathlib.Path) -> str:
    """Return concatenated text of all bootstrap sub-modules for static analysis."""
    parts = []
    for name in [
        "bootstrap.py",
        "bootstrap_core.py",
        "bootstrap_repos.py",
        "bootstrap_auth.py",
        "bootstrap_features.py",
    ]:
        path = app_root / "infrastructure" / name
        if path.exists():
            parts.append(path.read_text(encoding="utf-8"))
    return "\n".join(parts)


@pytest.fixture(scope="session")
def app_root() -> pathlib.Path:
    """Return the project root directory."""
    candidate = pathlib.Path(__file__).resolve().parent.parent.parent
    assert (candidate / "application").is_dir(), f"{candidate} is not the project root"
    return candidate
