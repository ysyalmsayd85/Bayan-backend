# AGENTS.md — Bayan backend

Working directly in the codebase should keep these three CI gates green.

## Verification commands (run before committing)

Work from `Bayan-backend-main/` (the `uv` venv lives here).

```sh
# Lint — zero findings
uv run ruff check .

# Format — nothing to reformat
uv run ruff format --check .

# Types — strict mypy, migrations excluded (CI parity)
uv run mypy . --exclude migrations/
```

## Tests

The full, CI-equivalent suite needs local Postgres + Redis (MySQL/Postgres both
supported; the canonical CI env uses `bayan_test` on `localhost`):

```sh
DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/bayan_test" \
REDIS_URL="redis://localhost:6379/0" \
ADMIN_API_KEY="ci-test-admin-key" \
uv run pytest tests/ -m "not integration" -q --timeout=120 -p no:cacheprovider
```

Notes:

- The test DB fixture runs real Alembic migrations (`alembic upgrade head`), so
  new schema changes are exercised before any code path reads them.
- The migration fixture log level is deliberately enabled:
  `fileConfig(..., disable_existing_loggers=False)` — do not "fix" it back.
- `tests/integration/` requires the same local stack and is selected explicitly
  with `-m integration`; its conftest injects integration-only env at *run*
  time (fixture), not import time, so the unit pass is never polluted.
- Admin-API tests derive the request key from
  `get_settings().ADMIN_API_KEY` — never hardcode a literal that drifts from CI.
- Health/metrics and all rate limiters fail closed (429/503) in production when
  Redis is down and degrade to their in-memory window in dev/CI (R14 policy).