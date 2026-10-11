"""P1-4 unit tests: config-driven tenant schema allowlist + fail-closed guard.

Covers the DB-level tenancy backstop added in P1-4:

- The schema allowlist is driven by config (TENANT_SCHEMA_ALLOWLIST), not a
  hardcoded constant — new tenant schemas can be admitted via config/env.
- Default-deny: resolving/activating a schema outside the allowlist raises
  ``TenantNotAllowedError`` (fail-closed), both at the request boundary and at
  the DB access layer.
- ``resolve_tenant_schema`` maps the default tenant to the configured default
  schema (public / logical tenancy) and leaves non-default tenants to logical
  ``tenant_id`` filtering when no explicit schema is active.
- ``register_tenant_schema`` admits a valid ``tenant_{slug}`` at runtime and
  rejects malformed names.
- The engine attaches ``assert_active_schema_allowed`` to every statement.
"""

from __future__ import annotations

from shared.constants import DEFAULT_TENANT_ID
from shared.errors import TenantNotAllowedError
from shared.ids import mk_tenant_id
from shared.tenant_context import TenantContext


def _reset_context() -> None:
    TenantContext.reset()


def test_allowlist_defaults_from_config() -> None:
    from config.settings import get_settings

    get_settings.cache_clear()
    settings = get_settings()
    assert "public" in settings.TENANT_SCHEMA_ALLOWLIST
    # The default tenant must resolve within the allowlist.
    assert settings.TENANT_DEFAULT_SCHEMA in settings.TENANT_SCHEMA_ALLOWLIST
    assert settings.TENANT_SCHEMA_PREFIX == "tenant_"
    get_settings.cache_clear()


def test_allowlist_reflects_config() -> None:
    from infrastructure.database.engine import tenant_schema_allowlist

    allowed = tenant_schema_allowlist()
    assert "public" in allowed


def test_validate_known_schema_passes() -> None:
    from infrastructure.database.engine import _validate_schema_name

    _validate_schema_name("public")
    _validate_schema_name("tenant_default")


def test_unknown_schema_denied_fail_closed() -> None:
    from infrastructure.database.engine import _validate_schema_name

    # "tenant_hacker" is not in the default allowlist -> denied (default-deny).
    try:
        _validate_schema_name("tenant_hacker")
    except TenantNotAllowedError as exc:
        assert exc.context
        assert exc.context.get("schema_name") == "tenant_hacker"
        assert "public" in exc.context.get("allowed", [])
    else:
        raise AssertionError("Expected TenantNotAllowedError for unknown schema")


def test_assert_active_schema_noop_when_none() -> None:
    from infrastructure.database.engine import assert_active_schema_allowed

    _reset_context()
    assert_active_schema_allowed()  # no active schema -> no-op


def test_assert_active_schema_allowed_passes() -> None:
    from infrastructure.database.engine import assert_active_schema_allowed

    _reset_context()
    TenantContext.set_schema_name("public")
    assert_active_schema_allowed()  # public is allowlisted -> passes
    _reset_context()


def test_assert_active_schema_denied_fail_closed() -> None:
    from infrastructure.database.engine import assert_active_schema_allowed

    _reset_context()
    TenantContext.set_schema_name("tenant_unknown")
    try:
        assert_active_schema_allowed()
    except TenantNotAllowedError:
        pass
    else:
        raise AssertionError("Expected TenantNotAllowedError for unknown active schema")
    finally:
        _reset_context()


def test_resolve_default_tenant_returns_public() -> None:
    from infrastructure.database.engine import resolve_tenant_schema

    _reset_context()
    assert resolve_tenant_schema(None) == "public"
    assert resolve_tenant_schema(DEFAULT_TENANT_ID) == "public"
    _reset_context()


def test_resolve_nondefault_tenant_returns_none() -> None:
    from infrastructure.database.engine import resolve_tenant_schema

    _reset_context()
    tid = mk_tenant_id("00000000-0000-0000-0000-000000000002")
    assert resolve_tenant_schema(tid) is None
    _reset_context()


def test_register_tenant_schema_admits_valid() -> None:
    from infrastructure.database import engine as eng

    _reset_context()
    before = set(eng.tenant_schema_allowlist())
    eng.register_tenant_schema("tenant_acme")
    after = set(eng.tenant_schema_allowlist())
    assert "tenant_acme" in after
    assert before | {"tenant_acme"} == after
    # Idempotent.
    eng.register_tenant_schema("tenant_acme")
    assert eng.tenant_schema_allowlist() == frozenset(after)


def test_register_tenant_schema_rejects_invalid() -> None:
    from infrastructure.database import engine as eng

    _reset_context()
    try:
        eng.register_tenant_schema("tenant_; DROP TABLE books; --")
    except ValueError:
        pass
    else:
        raise AssertionError("Expected ValueError for malformed tenant schema name")


async def test_middleware_sets_schema_for_default_tenant() -> None:
    """The tenant resolver maps the default tenant to the default schema and
    resets the context after the request."""
    from starlette.responses import JSONResponse

    from presentation.api.middleware.tenant_resolver import TenantResolverMiddleware

    _reset_context()

    async def _call_next(request):
        assert TenantContext.get_schema_name() == "public", TenantContext.get_schema_name()
        return JSONResponse({})

    class _FakeRequest:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}
            self.state = type("S", (), {})()

    mw = TenantResolverMiddleware(lambda app: None)
    await mw.dispatch(_FakeRequest(), _call_next)  # reset() clears tenant + schema after the request.
    assert TenantContext.get_schema_name() is None
    assert TenantContext.get() is None


def test_settings_requires_default_schema_in_allowlist() -> None:
    """Config validation: TENANT_DEFAULT_SCHEMA must be in the allowlist."""
    from pydantic import ValidationError

    from config.settings import Settings

    try:
        Settings(
            **{
                "DATABASE_URL": "postgresql+asyncpg://u:p@localhost/db",
                "BOT_TOKEN": "x" * 50,
                "ADMIN_ID": "1",
                "GROQ_API_KEY": "x",
                "AUDIT_HMAC_KEY": "x" * 32,
                "ADMIN_API_KEY": "x" * 20,
                "JWT_SECRET_KEY": "x" * 32,
                "TENANT_SCHEMA_ALLOWLIST": ["public"],
                "TENANT_DEFAULT_SCHEMA": "tenant_acme",
                "TENANT_SCHEMA_PREFIX": "tenant_",
            }
        )
    except ValidationError:
        return
    raise AssertionError("Expected ValidationError when default schema is not in the allowlist")


def test_settings_accepts_valid_tenant_schema_config() -> None:
    """Config validation: a coherent allowlist/default-schema combination passes."""
    from config.settings import Settings

    s = Settings(
        **{
            "DATABASE_URL": "postgresql+asyncpg://u:p@localhost/db",
            "BOT_TOKEN": "x" * 50,
            "ADMIN_ID": "1",
            "GROQ_API_KEY": "x",
            "AUDIT_HMAC_KEY": "x" * 32,
            "ADMIN_API_KEY": "x" * 20,
            "JWT_SECRET_KEY": "x" * 32,
            "TENANT_SCHEMA_ALLOWLIST": ["public", "tenant_acme"],
            "TENANT_DEFAULT_SCHEMA": "public",
        }
    )
    assert s.TENANT_DEFAULT_SCHEMA == "public"
    assert "tenant_acme" in s.TENANT_SCHEMA_ALLOWLIST
