"""Verify .env.example documents every settings field defined by the app.

This is the config-schema guard wired into CI (P4-7).  It introspects the
pydantic settings models in ``config/settings.py`` and
``config/auth_settings.py`` and asserts that each field's environment
variable name appears in ``.env.example`` (either ``KEY=…`` or a commented
``# KEY=…`` line).

Exit codes:
  0  — every documented setting is present in .env.example
  1  — one or more settings are missing (list printed to stderr)

Usage:
    python scripts/check_env_schema.py [path/to/.env.example]
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

# Ensure the project root is importable regardless of how the script is invoked
# (e.g. `python scripts/check_env_schema.py` vs `uv run python` from root).
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

_ENV_EXAMPLE_DEFAULT = _ROOT / ".env.example"


def _collect_env_var_names() -> list[str]:
    """Return the effective env-var name for every settings field."""
    names: list[str] = []

    from config.auth_settings import AuthSettings
    from config.settings import Settings

    for cls in (Settings, AuthSettings):
        for name, field in cls.model_fields.items():
            # Prefer the validation_alias (pydantic-settings env source name) when
            # it is a plain string, else pydantic's resolved alias, else the name.
            va = field.validation_alias
            env_name: str | None = None
            if isinstance(va, str):
                env_name = va
            elif isinstance(field.alias, str):
                env_name = field.alias
            else:
                env_name = name
            if env_name.startswith("_"):
                continue
            names.append(env_name)

    return sorted(set(names))


def _parse_env_example(path: Path) -> set[str]:
    """Read .env.example and collect the keys it mentions (commented or not)."""
    keys: set[str] = set()
    pattern = re.compile(r"^\s*#?\s*([A-Z][A-Z0-9_]*)\s*=")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"ERROR: cannot read {path}: {exc}", file=sys.stderr)
        sys.exit(2)
    for line in text.splitlines():
        m = pattern.match(line)
        if m:
            keys.add(m.group(1))
    return keys


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    example_path = Path(argv[0]) if argv else _ENV_EXAMPLE_DEFAULT

    documented = _collect_env_var_names()
    present = _parse_env_example(example_path)
    missing = [k for k in documented if k not in present]

    if missing:
        print(
            f"ERROR: .env.example is missing {len(missing)} documented setting(s):",
            file=sys.stderr,
        )
        for key in missing:
            print(f"  - {key}", file=sys.stderr)
        return 1

    print(f"OK: all {len(documented)} documented settings present in {example_path.name}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
