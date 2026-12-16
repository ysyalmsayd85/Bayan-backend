# Bayan Full-Stack Development Setup

Covers both backend (`backend/Bayan-backend-main/`) and frontend (`frontend/Bayan-frontend-main/`).

---

## Repository Layout

```
.
├── backend/Bayan-backend-main/     # Python backend (FastAPI + aiogram + SQLAlchemy)
├── frontend/Bayan-frontend-main/   # Next.js frontend (React + Zustand)
├── docs/                           # This unified setup guide
└── REMEDIATION_PLAN.md             # Master remediation plan
```

---

## Quick Start

```bash
# 1. Infrastructure (PostgreSQL + Redis)
cd backend/Bayan-backend-main
cp .env.example .env
# Edit .env — set at minimum: BOT_TOKEN, ADMIN_ID, DATABASE_URL,
#   JWT_SECRET_KEY, GROQ_API_KEY, AUDIT_HMAC_KEY
docker compose up -d postgres redis

# 2. Backend
pip install -e ".[dev]"
python scripts/create_all_tables.py
python start_server.py                      # API at http://0.0.0.0:8000

# 3. Frontend (separate terminal)
cd frontend/Bayan-frontend-main
cp .env.example .env.local
# Set NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1
pnpm install
pnpm dev                                    # App at http://localhost:3000
```

---

## Backend Setup (Python + FastAPI)

### Prerequisites

| Tool | Version | Notes |
|------|---------|-------|
| Python | 3.11+ | 3.12 recommended |
| Docker | 24+ | With Compose v2 |
| pip | 24+ | |

### Environment

| Variable | Description |
|----------|-------------|
| `BOT_TOKEN` | Telegram Bot API token from @BotFather |
| `ADMIN_ID` | Numeric Telegram user ID of the bot admin |
| `DATABASE_URL` | e.g. `postgresql+asyncpg://postgres:postgres@localhost:5432/bayan` |
| `JWT_SECRET_KEY` | HMAC secret (>= 32 bytes) |
| `GROQ_API_KEY` | Groq LLM inference key |
| `AUDIT_HMAC_KEY` | Audit log HMAC signing key (>= 32 bytes) |

See `backend/Bayan-backend-main/.env.example` for all optional variables.

### Commands

| Action | Command |
|--------|---------|
| Start DB + Redis | `docker compose up -d postgres redis` |
| Start all services | `docker compose up -d` |
| Install deps | `pip install -e ".[dev]"` |
| Create DB tables | `python scripts/create_all_tables.py` |
| Run migrations | `alembic upgrade head` |
| Run API server | `python start_server.py` |
| Run bot | `python -m entrypoints.bot_main` |
| Run core worker | `python -m entrypoints.worker_main` |
| Run library worker (content extraction only; run **one** instance) | `python -m entrypoints.library_worker_main` |
| Seed admin | `python scripts/seed_admin.py` |

### Docker Services

| Service | Image | Port | Health |
|---------|-------|------|--------|
| PostgreSQL | postgres:15-alpine | 5432 | pg_isready |
| Redis | redis:7.4-alpine | 6379 | redis ping |
| API | local build | 8000 | GET /health/ready |
| Bot | local build | 8080 | GET /health |
| Worker | local build | 9090 | GET /health |

### Testing

```bash
ruff check .          # Lint
mypy .                # Type check
pytest                # Unit + integration tests
pytest --cov=.        # With coverage
pytest -m "not integration"  # Fast subset (no DB/Redis)
```

---

## Frontend Setup (Next.js)

### Prerequisites

| Tool | Version |
|------|---------|
| Node.js | 20+ |
| pnpm | 9+ |

### Environment

| Variable | Description | Default |
|----------|-------------|---------|
| `NEXT_PUBLIC_API_BASE_URL` | Backend API base URL | `http://localhost:8000/api/v1` |
| `NEXT_PUBLIC_TELEGRAM_BOT_USERNAME` | Telegram bot username (login button) | (unset) |

Feature flags in `.env.example` — all default to `true` except gamification, content-licensing, content-reporting, self-publishing (default `false`).

### Commands

| Action | Command |
|--------|---------|
| Install | `pnpm install` |
| Dev server | `pnpm dev` |
| Build | `pnpm build` |
| TypeScript check | `npx tsc --noEmit` |
| Lint | `pnpm lint` |
| Unit tests | `pnpm test` |
| Coverage | `pnpm test:coverage` |
| E2E tests | `pnpm test:e2e` |

### Testing

```bash
pnpm test                         # vitest run (382+ tests)
pnpm test:coverage                # with coverage report
pnpm test:e2e                     # Playwright (12 specs)
pnpm lint                         # ESLint
```

---

## Running Full Stack

```mermaid
flowchart LR
    subgraph Backend
        API["API Server<br/>:8000"]
        Bot["Telegram Bot<br/>:8080"]
        Worker["Worker<br/>:9090"]
    end
    subgraph Infrastructure
        PG[("PostgreSQL<br/>:5432")]
        Redis[("Redis<br/>:6379")]
    end
    subgraph Frontend
        FE["Next.js App<br/>:3000"]
    end
    FE --> API
    API --> PG
    API --> Redis
    Bot --> PG
    Bot --> Redis
    Worker --> PG
    Worker --> Redis
```

**Terminal 1 (infrastructure):**
```bash
cd backend/Bayan-backend-main
docker compose up -d postgres redis
```

**Terminal 2 (backend API):**
```bash
cd backend/Bayan-backend-main
python start_server.py
```

**Terminal 3 (frontend):**
```bash
cd frontend/Bayan-frontend-main
pnpm dev
```

Open `http://localhost:3000` — the frontend talks to `http://localhost:8000/api/v1`.

---

## Related Documentation

| Document | Location |
|----------|----------|
| API Contract | `frontend/Bayan-frontend-main/docs/API_CONTRACT.md` |
| Error Codes | `frontend/Bayan-frontend-main/docs/ERROR_CODES.md` |
| Backend Project Map | `backend/Bayan-backend-main/PROJECT_MAP.md` |
| Architecture Decisions | `Bayan-backend-main/docs/adr/ (planned)` |
| Database ERD | `Bayan-backend-main/docs/erd/DATABASE_ERD.md (planned)` |
| Frontend Architecture | `frontend/Bayan-frontend-main/AGENTS.md` |
| Deployment | `Bayan-backend-main/docs/deployment_guide.md (planned — see frontend docs/deployment_guide.md for backend deployment info)` |
