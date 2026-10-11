# Bayan — Architecture

> **Verified against:** `800f0f2` (post-Phase-1 tree), 2026-10-10.
> Merges FE `ARCHITECTURE.md` layer rules + BE Clean/Hexagonal layout + `CALL_FLOW_REPORT.md`
> flows **re-traced to current file:line** (stale line numbers and fixed bugs corrected, §7).

## 1. Frontend layering (Next.js App Router SPA, no `app/api`)

```
app/                 # 19 pages: 16 static + /book/[id] + /author/[name] + library/submissions
components/          # domain-grouped (reader/, library/, discover/, admin/ ~18 tab components…)
lib/api/             # 33 modules + client.ts (axios + R4-05 refresh lock) + contracts.ts (pending-contract registry)
lib/hooks/           # 39 hooks (useReader, useDiscover, useIsAdmin, useOnline…)
lib/stores/          # 16 Zustand stores · lib/i18n/ (10 locales) · lib/security/authz.ts
lib/feature-flags.ts # single source of truth for NEXT_PUBLIC_FEATURE_* (all verified present)
```

Rules: one API module per resource; hooks never swallow errors (D14); admin UI is code-split
(`components/admin/dynamic-tabs.tsx`, `next/dynamic`) and its gating is cosmetic —
`useIsAdmin` is a hint; real enforcement is backend `require_admin_any`
(`authz.ts:verifyAdminBackendAccess` hides admin UI on 403). Markdown renders through
`rehype-sanitize` (`javascript:`/`data:` stripped). Contract tests live in `tests/api/`
(`*.contract.test.ts` assert emitted shapes; blocked-on-backend items stay flagged).

**Current token posture (supersedes `ARCHITECTURE.md`'s "interim sessionStorage" note):**
access token in memory only; refresh in httpOnly `bayan_refresh` cookie (`Path=/`,
`Secure` from `COOKIE_SECURE`, `SameSite=Strict`) when `NEXT_PUBLIC_AUTH_REFRESH_COOKIE=true`;
cross-tab rotation via `BroadcastChannel('bayan-auth')` (`lib/api/client.ts:59-224`).

## 2. Backend layout (Clean/Hexagonal + DDD, punq DI)

```
domain/              # 34 entities · 6 services (auto_categorize, book_hash, search_intent…) · 4 value objects
application/         # ports/ (external + repositories) · use_cases/ (auth 28, chat, billing, harvest…) · dto/ · services/
infrastructure/      # 70 adapters (SQLAlchemy repos, Redis, R2, Groq/Gemini, Argon2…) · bootstrap*.py (composition root)
                     # database/ (ORM, engine pool 5/5, tenant_schema.py) · consumers/ · jobs/
presentation/api/    # app.py (create_app) · routers/ (36 files, 197 decorator ops) · deps_*.py · middleware/ · schemas/
presentation/telegram/ # 13 handlers (search, chat, download, admin, channel_listener…) — same use cases as HTTP
presentation/cards/  # Telegram card renderers
entrypoints/         # api_main.py (:8000) · bot_main.py (:8080) · worker_main.py (:9090) · _lifecycle.py
config/              # settings.py + auth_settings.py + billing/branding/constants/conv_states/rate_limits
shared/              # result.py (Result monad) · tenant_context.py · ids/errors/tracing
migrations/versions/ # 56 Alembic revisions (0052–0056 latest: push subs, rating denorm, note anchors, tenant constraints)
```

Invariants (all verified present): every use case returns `Result[Output, AppError]`
(`shared/result.py`); every data path crosses a `Port`; repos read tenancy from
`TenantContext` (`shared/tenant_context.py:33`); errors map via `http_error` →
`app_error_to_code/status` (`presentation/api/dependencies.py:204-220`) to the shapes in
`docs/04-contracts/appendix-error-codes.md`.

## 3. Request lifecycle (re-traced, current lines)

`entrypoints/api_main.py` (uvicorn) → `create_app` (`presentation/api/app.py`):
middleware stack `app.py:148-195` (CORS w/ credentials → GZip → rate limiter → metrics →
observability → tracing → `TenantResolverMiddleware` → `TrustedHostMiddleware` outermost;
Starlette runs later-added first) → `api_router` at `/api/v1` (`app.py:195`; local-storage
router only if `STORAGE_BACKEND=local`, `app.py:199-204`) → system probes at root via
`add_api_route` → DI `get_container()` → guards (`get_current_user` JWT / `require_admin_any`
/ `get_optional_user`) → use case → repo adapter (async session) → Pydantic `response_model`.

## 4. Auth flow (re-traced — old report's lines/auth-cookie claims corrected)

- Register `POST /auth/register` (`auth_router.py:388`, 201): rate-limit → `RegisterUserUseCase`
  (email+password≥8, `EMAIL_ALREADY_EXISTS`, tenant slug retry `-2..-99`, Argon2 hash,
  `UNVERIFIED` user, 6-digit code via `secrets`, Redis `verify:{email}:{code}` 10 min, SMTP send).
- Login `POST /auth/login` (`auth_router.py:341`): rate-limit → `LoginWithPasswordUseCase`
  (repo lookup, Argon2 verify, 2FA branch → challenge token) → `IssueSessionUseCase`
  (JWT access + rotating refresh, `UserSession` row) → login-event row.
- Cookies (R7/R8 applied — report's "`bayan_session` + lax" is stale):
  only `bayan_refresh` httpOnly (`Path=/`, 30 d, `Secure`⇐`COOKIE_SECURE`)
  (`auth_router.py:139-162`); **no `bayan_session` cookie anymore**.
- Refresh `POST /auth/refresh` (`auth_router.py:234`): body token → cookie → `""`;
  rotation + reuse detection (reuse kills session + audit metric).
- Logout (`auth_router.py:287`): revokes session + blacklists access token (Redis).
- WS `WS /api/v1/ws/{user_id}` (`websocket_router.py:115`): R11 — `?token=` rejected (1008),
  origin checked, per-IP handshake budget, first `{"type":"auth","token"}` frame ≤30 s.

## 5. Tenancy backstop (`config/settings.py:126-158`)

```
request ── TenantResolverMiddleware ──▶ tenant slug ──▶ schema = tenant_<slug> ──▶ ALLOWLIST?
   │                                        │                              ├─ NO  → deny (fail-closed,
   │                                        └─ none → public (legacy)      │     request + DB layer)
   └─ logical tenant_id column filtering (primary mechanism)               └─ YES → allow
```

`TENANT_SCHEMA_ALLOWLIST=[public, tenant_default]`, `TENANT_SCHEMA_PREFIX=tenant_`,
`TENANT_DEFAULT_SCHEMA=public` (must stay in allowlist — all physical tables live in
`public`). Admitting a tenant = config change, no code edit. Full model: `docs/security.md`
(BE, living) → `docs/06-security.md` (Phase 3.6).

## 6. Worker & bot (re-traced — line numbers current)

`worker_main.py`: harvest loop (`:249`, polls `daily_download_queue` + PG `LISTEN/NOTIFY` `:108`)
+ account-purge + provider-refresh + session-cleanup + content-extraction (PDF/epub→`book_contents`)
+ `pg_dump` backup loop (`:412`), fanned out at `:635+`, all honoring `_shutdown_event`.
`bot_main.py`: aiogram polling → 13 handlers → same use cases as HTTP.
Reported-unwired `repo_comparison_job.py` (Aug audit): **zero references at HEAD** — do not act without re-check.

## 7. Stale claims this replaces

FE `ARCHITECTURE.md`: dangling `BAYAN_FRONTEND_REMEDIATION_PLAN.md` ref; "13 system tabs"
(~18 tab components today); "sessionStorage interim" token posture (cookie mode live);
`HIGHLIGHTS`/`READING_PROGRESS_SYNC`/`ADMIN_RESTORE_BACKUP` flagged pending (anchors, progress
sync, backup endpoints all exist — registry needs a cleanup pass, Phase 3.4).
`CALL_FLOW_REPORT.md` (archived): all router line numbers drifted (e.g. login `:266`→`:341`);
`bayan_session`+lax cookie step superseded by R7/R8; C2 (dual login repos —
`sqlalchemy_user_account_repo.py` **and** `sqlalchemy_user_repo.py` both present) still OPEN;
C3 (refresh-race tests)/C7 (harvest semaphore)/C8 (backup at scale) carried as backlog.
BE `PROJECT_MAP.md` counts (19 entities/44 adapters/12 handlers/12 routers) → 34/70/13/36 files.
