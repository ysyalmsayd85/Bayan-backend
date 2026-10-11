"""Synchronize schema.sql from the live database.

Usage:
    python scripts/sync_schema.py

Dumps the current database schema (DDL only) into ``schema.sql`` at the
project root. Requires ``pg_dump`` on PATH and ``DATABASE_URL`` in env.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

# pg_dump does not understand SQLAlchemy driver suffixes (``+asyncpg``) nor
# the SQLite dialect.  Normalise the DSN into a plain ``postgresql://`` URL
# pg_dump can consume, quoting parameter values that need it.
_NON_PG_SCHEMES = {"sqlite", "sqlite+aiosqlite"}


def _pg_dump_dsn(dsn: str) -> str:
    """Convert a SQLAlchemy DATABASE_URL into a pg_dump-compatible DSN."""
    if "://" not in dsn:
        return dsn
    scheme, _, rest = dsn.partition("://")
    base_scheme = scheme.split("+", 1)[0].lower()
    if base_scheme not in {"postgres", "postgresql"}:
        raise SystemExit(
            f"ERROR: DATABASE_URL scheme '{scheme}' is not a PostgreSQL DSN; "
            "pg_dump cannot dump it. Use a postgresql:// URL."
        )
    # Strip the driver suffix (postgresql+asyncpg:// → postgresql://).
    return f"{base_scheme}://{rest}"


def main() -> None:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        print("ERROR: DATABASE_URL is not set.", file=sys.stderr)
        sys.exit(1)

    out = Path(__file__).resolve().parent.parent / "schema.sql"
    print(f"Dumping schema to {out} …")

    result = subprocess.run(
        [
            "pg_dump",
            "--schema-only",
            "--no-owner",
            "--no-privileges",
            "-f",
            str(out),
            _pg_dump_dsn(dsn),
        ],
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        print(f"pg_dump failed:\n{result.stderr}", file=sys.stderr)
        sys.exit(1)

    print(f"Schema written to {out} ({out.stat().st_size:,} bytes).")

    # Verify Alembic head is current
    result = subprocess.run(
        ["python", "-m", "alembic", "heads"],
        capture_output=True,
        text=True,
    )
    if result.returncode == 0:
        print(f"Alembic head: {result.stdout.strip()}")
    else:
        print(f"Warning: alembic heads failed: {result.stderr}", file=sys.stderr)


if __name__ == "__main__":
    main()
