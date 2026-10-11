# FRONTEND_ARCHITECTURE_REPORT.md

**Project:** Bayan backend
**Method:** This repository is **backend-only**. Frontend findings are sourced from `docs/SYSTEM_ASSESSMENT.md` (authoritative assessment committed to this repo), the committed `.agents/skills/ui-ux-pro-max` design-system tooling, and the Telegram presentation layer that ships in this repo. Live frontend source lives in a separate repo.
**Confidence legend:** `EXTRACTED` = measured from committed docs/tooling. `INFERRED` = derived. `AMBIGUOUS` = conflicting evidence.

---

## 1. Frontend Stack (from `docs/SYSTEM_ASSESSMENT.md` §8.1, `EXTRACTED`)

- **Next.js 16 App Router + React 19**
- **Zustand 5** global state (14 stores)
- **Tailwind CSS 4** styling
- **Framer Motion** animation
- **RTL-first (Arabic)** with LTR support — UI is designed RTL-primary
- **PWA**: service worker, offline caching, install prompt
- TypeScript **strict** (`tsc --noEmit` clean), ESLint configured and passing
- Frontend CI: `frontend.yml` runs ESLint + tsc + vitest coverage + Next.js build on push/PR (`EXTRACTED`)

## 2. Backend ↔ Frontend Contract (this repo's responsibility)

- The backend exposes the **143-route HTTP API** (API_REPORT.md §1) consumed by the Next.js frontend, plus a **Telegram bot surface** (`presentation/telegram/`) consumed by the Telegram client.
- Auth contract: JWT (HS256) + sessions; OAuth (Google), Telegram, API keys, 2FA — per `docs/SYSTEM_ASSESSMENT.md` §"Authentication" (`EXTRACTED`).
- OpenAPI spec is generated via `scripts/generate_openapi.py` — the frontend should treat this as the single source of truth for typed API clients (generated client recommended) (`INFERRED`).

## 3. Telegram Presentation Layer (in this repo)

- 13 handler files under `presentation/telegram/handlers/` (`EXTRACTED`): start, help, search, download, book_action, chat, categories, channel_listener, callbacks + admin_* (handler, queue, upload, users).
- Middleware + `router.py` wiring; bot entrypoint at `entrypoints/bot_main.py` (`EXTRACTED`).
- **`categories_handler.py` is 600 lines** — the only >500-line Telegram module (CODE_QUALITY_REPORT §1) (`EXTRACTED`).
- **Coverage gap:** Telegram bot has **0% test coverage** (`docs/SYSTEM_ASSESSMENT.md` §3.2, `EXTRACTED`) — high-priority untested surface.

## 4. Design System Tooling (committed to this repo)

- `.agents/skills/ui-ux-pro-max/` bundles an 84-style / 192-palette / 74-fontpair design database plus a `design_system.py` generator (1,371 lines) (`EXTRACTED`). This is CI/agent-side tooling, not shipped to end users.
- Implication: visual design tokens (colors, typography, spacing) can be generated and then compiled into the Next.js Tailwind theme; keep the generated theme in sync with backend-driven content cards (`INFERRED`).

## 5. Frontend Quality Gates (from committed assessment, `EXTRACTED`)

| Metric | Result | Threshold |
|---|---|---|
| Statements | 59.16% | 59% |
| Branches | 47.35% | 47% |
| Functions | 55.95% | 55% |
| Lines | 60.23% | 60% |
| Tests passing | 1,224 (156 files) | — |

## 6. Gaps & Recommendations

| # | Finding | Severity | Confidence | Recommendation |
|---|---|---|---|---|
| F1 | Telegram bot untested (0%) | high | `EXTRACTED` | Add handler unit tests + dialog snapshots |
| F2 | ~40% statements uncovered; complex screens untested (auth, premium chat, admin) | medium | `EXTRACTED` | Prioritize auth/admin coverage toward 70% |
| F3 | No visual regression testing | medium | `EXTRACTED` | Adopt Chromatic/Percy on the frontend repo |
| F4 | No Storybook component library | low | `EXTRACTED` | Introduce Storybook for shared components |
| F5 | No API versioning on backend → client breakage risk | medium | `INFERRED` | Version API (API_REPORT §9) before multiple clients ship |
| F6 | Categories handler 600-line monolith | low | `EXTRACTED` | Split handler per intent |
| F7 | Design tokens hand-maintained | low | `INFERRED` | Generate Tailwind theme from ui-ux-pro-max output |

**Note:** Detailed frontend code-level architecture (routes, store shapes, component tree) must be audited in the frontend repo; this report documents the contract and readiness evidence available from the backend repo.
