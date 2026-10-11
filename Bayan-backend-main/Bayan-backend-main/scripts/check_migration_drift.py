"""Detect schema drift between ORM models and Alembic migration head.

Runs ``alembic revision --autogenerate`` in a temporary directory, then
inspects the generated migration script.  If it contains any ``upgrade()``
operations beyond ``pass``, the ORM models have diverged from the migration
history and the check fails.

Usage:
    python scripts/check_migration_drift.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def _project_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main() -> int:
    root = _project_root()
    with tempfile.TemporaryDirectory(prefix="drift_check_"):
        msg = "drift-check"
        cmd = [
            sys.executable,
            "-m",
            "alembic",
            "revision",
            "--autogenerate",
            "-m",
            msg,
            "--rev-id",
            "drift_check_temp",
            "-d",
            os.path.join(root, "migrations", "versions"),
        ]
        env = os.environ.copy()
        env["PYTHONPATH"] = root

        result = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True)

        if result.returncode != 0:
            print(f"alembic revision --autogenerate failed:\n{result.stderr}", file=sys.stderr)
            return 1

        # Find the generated file
        versions_dir = Path(root) / "migrations" / "versions"
        generated = versions_dir / "drift_check_temp_drift_check.py"
        if not generated.exists():
            for f in versions_dir.iterdir():
                if f.name.startswith("drift_check_temp"):
                    generated = f
                    break

        if not generated.exists():
            print("No drift-check migration generated — schema is in sync.", file=sys.stderr)
            return 0

        try:
            content = generated.read_text()

            # Check the upgrade() function body for real operations
            in_upgrade = False
            upgrade_lines = []
            for line in content.splitlines():
                stripped = line.strip()
                if stripped.startswith("def upgrade()"):
                    in_upgrade = True
                    continue
                if in_upgrade:
                    if stripped.startswith("def ") or stripped.startswith("# downgrade"):
                        break
                    if stripped and stripped != "pass":
                        upgrade_lines.append(stripped)

            if upgrade_lines:
                print("SCHEMA DRIFT DETECTED! The ORM models diverge from migration head:", file=sys.stderr)
                for ln in upgrade_lines:
                    print(f"  {ln}", file=sys.stderr)
                print("\nRun: alembic revision --autogenerate -m 'describe the change'", file=sys.stderr)
                return 1
            else:
                print("Schema is in sync — no drift detected.", file=sys.stderr)
                return 0
        finally:
            generated.unlink(missing_ok=True)
            cache_dir = versions_dir / "__pycache__"
            if cache_dir.is_dir():
                shutil.rmtree(cache_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
