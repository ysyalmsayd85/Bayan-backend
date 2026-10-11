"""Integration tests for golden-rule isolation — provider IDs at boundary.

BAYAN AUTH MIGRATION — Phase 12, Batch 12.C

The golden rule of the Bayan auth migration:
  ``TelegramId`` and ``GoogleSub`` (provider-specific IDs) appear ONLY in:
    1. ``shared/ids.py`` (type definitions)
    2. ``application/auth/identity_resolver.py`` (ACL bridge)
    3. Infrastructure adapters

  No use case, no domain entity, no API handler, no presentation layer
  module should import ``TelegramId`` or ``GoogleSub`` directly.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

# Directories that are exempt from the golden rule (they are the boundary).
ALLOWED_DIRS: tuple[str, ...] = (
    "shared/",
    "application/auth/",  # IdentityResolver ACL bridge
    "infrastructure/adapters/",  # adapter layer — speaks provider IDs
    "infrastructure/database/",  # DB models may reference provider columns
)

# Allowed files (outside allowed dirs) that may import provider IDs.
ALLOWED_FILES: tuple[str, ...] = (
    "tests/",  # tests can import whatever they need
    "config/",  # config may hold provider-related settings
)

# Files that MUST be checked (no exemption)
FORBIDDEN_FILES: tuple[str, ...] = (
    "application/use_cases/",
    "application/ports/",
    "application/admin/",
    "application/dto/",
    "presentation/",
    "domain/",
)


def _is_allowed(file_path: str) -> bool:
    """Return True if the file is allowed to import provider IDs."""
    for allowed_dir in ALLOWED_DIRS:
        if allowed_dir in file_path:
            return True
    return any(file_path.startswith(allowed_file) for allowed_file in ALLOWED_FILES)


def _should_check(file_path: str) -> bool:
    """Return True if the file SHOULD be checked (not exempt)."""
    if file_path.startswith("tests/"):
        return False
    return all(allowed_dir not in file_path for allowed_dir in ALLOWED_DIRS)


def _iter_python_files(root: pathlib.Path) -> list[pathlib.Path]:
    """Yield all Python files under *root*, excluding __pycache__."""
    return list(root.rglob("*.py"))


def _extract_imports(source: str) -> set[str]:
    """Extract all imported symbol names from Python source."""
    tree = ast.parse(source)
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                imports.add(alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name.split(".")[-1])
    return imports


# ── Test cases ──────────────────────────────────────────────────────────────────


def test_golden_rule_no_provider_ids_in_use_cases(app_root: pathlib.Path) -> None:
    """Fail if any use case imports TelegramId or GoogleSub."""
    use_case_dir = app_root / "application" / "use_cases" / "auth"
    violations: list[str] = []

    for py_file in use_case_dir.rglob("*.py"):
        source = py_file.read_text(encoding="utf-8")
        imports = _extract_imports(source)
        for provider_id in ("TelegramId", "GoogleSub"):
            if provider_id in imports:
                violations.append(f"{py_file.relative_to(app_root)} imports {provider_id}")

    assert not violations, "Golden rule violation — use cases must NOT import provider IDs:\n" + "\n".join(violations)


def test_golden_rule_no_provider_ids_in_domain(app_root: pathlib.Path) -> None:
    """Fail if any domain entity imports TelegramId or GoogleSub."""
    domain_dir = app_root / "domain"
    violations: list[str] = []

    for py_file in domain_dir.rglob("*.py"):
        source = py_file.read_text(encoding="utf-8")
        imports = _extract_imports(source)
        for provider_id in ("TelegramId", "GoogleSub"):
            if provider_id in imports:
                violations.append(f"{py_file.relative_to(app_root)} imports {provider_id}")

    assert not violations, "Golden rule violation — domain must NOT import provider IDs:\n" + "\n".join(violations)


def test_golden_rule_no_provider_ids_in_presentation(app_root: pathlib.Path) -> None:
    """Fail if any presentation layer module imports TelegramId or GoogleSub."""
    presentation_dir = app_root / "presentation"
    violations: list[str] = []

    for py_file in presentation_dir.rglob("*.py"):
        source = py_file.read_text(encoding="utf-8")
        imports = _extract_imports(source)
        for provider_id in ("TelegramId", "GoogleSub"):
            if provider_id in imports:
                violations.append(f"{py_file.relative_to(app_root)} imports {provider_id}")

    assert not violations, "Golden rule violation — presentation must NOT import provider IDs:\n" + "\n".join(
        violations
    )


def test_golden_rule_ports_use_only_user_id(app_root: pathlib.Path) -> None:
    """Fail if any auth port uses provider-specific types in signatures."""
    port_dir = app_root / "application" / "ports"
    violations: list[str] = []

    for py_file in port_dir.rglob("*.py"):
        source = py_file.read_text(encoding="utf-8")
        imports = _extract_imports(source)
        for provider_id in ("TelegramId", "GoogleSub"):
            if provider_id in imports:
                violations.append(f"{py_file.relative_to(app_root)} imports {provider_id}")

    assert not violations, "Golden rule violation — ports must NOT import provider IDs:\n" + "\n".join(violations)


# ── Fixtures ────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="session")
def app_root() -> pathlib.Path:
    """Return the project root directory (where setup.py/pyproject.toml lives)."""
    candidate = pathlib.Path(__file__).resolve().parent.parent.parent
    assert (candidate / "application").is_dir(), f"{candidate} is not the project root"
    return candidate
