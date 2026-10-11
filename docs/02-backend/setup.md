# Backend — Setup

> **Verified against:** `800f0f2`, 2026-10-10. Replaces BE `docs/SETUP.md` §Backend (stale parts in §5).

## 1. Layout (actual paths)

```
Bayan-backend-main/Bayan-backend-main/   # backend root (note double nesting from extraction)
├── entrypoints/  # api_main.py · bot_main.py · worker_main.py
├── config/  domain/  application/  infrastructure/  presentation/  shared/
├── migrations/versions/ (56) · tests/ (188 files) · scripts/ · ops/ · docs/
├── Dockerfile (python:3.11-slim, EXPOSE 8000+8080) · docker-compose.yml · pyproject.toml
└── .env.example · start_server.py · seed scripts in scripts/
```

## 2. Prerequisites & env

Python ≥3.11, Docker + Compose v2. Canonical runner is **`uv`** (`uv.lock` present;
`AGENTS.md` gates all use `uv run …`). Copy `.env.example` → `.env`; minimum keys:
`DATABASE_URL`, `JWT_SECRET_KEY` (≥32 B), `BOT_TOKEN`, `ADMIN_ID` (int, `settings.py:62`),
`GROQ_API_KEY`, `AUDIT_HMAC_KEY`. Dual-config trap: auth/JWT vars belong in `AuthSettings`
(`config/auth_settings.py`), everything else in `Settings` — wrong class is silently ignored.

## 3. Run

```bash
docker compose up -d postgres redis   # PG15 :5432, Redis 7 :6379
alembic upgrade head                  # 56 revisions (not create_all_tables for real envs)
uv run pytest tests/ -m "not integration" -q   # needs bayan_test DB + Redis (AGENTS.md for full env)
python -m entrypoints.api_main        # :8000 · bot_main (:8080) · worker_main (:9090)
python scripts/seed_admin.py          # super-admin seeding
```

Compose services: `migrations`, `bayan-api`, `bayan-bot`, `bayan-worker`, `redis`, `postgres`.
Health: `GET /health/ready` (API), WS/SSE alongside. Full stack diagram: `docs/00-overview.md` §3.

## 4. Gates (must stay green)

`uv run ruff check . --fail-fast` · `uv run ruff format --check .` ·
`uv run mypy . --exclude migrations/` (strict, py3.11). Status in this env: BLOCKED
(no `uv`/venv/PG/Redis — `docs/_evidence/tool-gates.txt`); never claimed green here.

## 5. Stale claims in BE `docs/SETUP.md` (do not copy)

`backend/…` + `frontend/…` sibling paths (actual: double-nested dirs above);
`REMEDIATION_PLAN.md`, `docs/adr/`, `docs/erd/`, `frontend/…/AGENTS.md` (none exist);
`pip install -e ".[dev]"` (canonical is `uv`); vitest "382+ tests / 12 specs" (269 files / 38 specs);
related-doc links to `docs/API_CONTRACT.md` (now `docs/04-contracts/`) and `deployment_guide.md (planned)`.
