"""Unit tests for the pooler-safe schema-pinning helpers.

These guard the fix for the Railway/Neon startup failure::

    asyncpg.exceptions.InvalidSchemaNameError:
        no schema has been selected to create in

which happens when the connection's ``search_path`` resolves to no existing
schema (Neon's pooled endpoint does not guarantee the session ``search_path``).
"""

from __future__ import annotations

import pytest

from infrastructure.database import schema_pinning as sp


def test_resolve_default_schema_defaults_to_public(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TENANT_DEFAULT_SCHEMA", raising=False)
    assert sp.resolve_default_schema() == "public"


def test_resolve_default_schema_honours_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TENANT_DEFAULT_SCHEMA", "tenant_acme")
    assert sp.resolve_default_schema() == "tenant_acme"


def test_resolve_migration_schema_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BAYAN_MIGRATION_SCHEMA", raising=False)
    monkeypatch.setenv("TENANT_DEFAULT_SCHEMA", "tenant_acme")
    assert sp.resolve_migration_schema() == "tenant_acme"

    monkeypatch.setenv("BAYAN_MIGRATION_SCHEMA", "public")
    assert sp.resolve_migration_schema() == "public"


def test_resolve_migration_schema_defaults_to_public(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BAYAN_MIGRATION_SCHEMA", raising=False)
    monkeypatch.delenv("TENANT_DEFAULT_SCHEMA", raising=False)
    assert sp.resolve_migration_schema() == "public"


@pytest.mark.parametrize("schema", ["public", "tenant_acme", "tenant_acme-corp", "_x", "A1"])
def test_quote_schema_identifier_accepts_valid(schema: str) -> None:
    assert sp.quote_schema_identifier(schema) == f'"{schema}"'


@pytest.mark.parametrize(
    "schema",
    [
        "",
        "1bad",
        "bad name",
        'evil"; DROP TABLE books; --',
        "a.b",
        "public, evil",
        "public;SELECT 1",
        "x" * 64,
    ],
)
def test_quote_schema_identifier_rejects_unsafe(schema: str) -> None:
    with pytest.raises(ValueError):
        sp.quote_schema_identifier(schema)


def test_set_search_path_sql_quotes_identifier() -> None:
    assert sp.set_search_path_sql("public") == 'SET search_path TO "public"'
    assert sp.set_search_path_sql("tenant_acme-corp") == 'SET search_path TO "tenant_acme-corp"'
