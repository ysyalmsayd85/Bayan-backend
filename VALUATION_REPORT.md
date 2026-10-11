# VALUATION REPORT — Bayan Arabic digital-library platform (system sale / investment)

Date: 2026-10-11 (UTC). Basis: **measured codebase facts** (counted this run, §2) + **verified
functional evidence** (our STRESS/FINAL/DETAILED test reports) + **2026 market data** (dev rates and
micro-SaaS transaction multiples, §6). No revenue exists yet, so revenue multiples cannot apply —
valuation is built on **replacement (cost-to-recreate) + strategic-asset adjustments**, the standard
method for pre-revenue technology. All assumptions are stated; ranges are honest, not precise.

**Headline: replacement cost ≈ $340k–$1.34M depending on build geography (central ≈ $540k–$670k
at MENA/Eastern-Europe blended rates). Fair tech-asset sale value in current state: $180k–$450k
(central ≈ $300k); strategic-buyer upside to ≈ $600k+. Pre-revenue solo project — price is for
technology + IP + documentation, not a business.**

---

## 1. What is being valued

Bayan: a full-stack Arabic-first digital-library SaaS — Next.js 16 PWA (19 routes, RTL, 10 locales,
offline-first) + FastAPI backend (36 router files, ~203 served endpoints, 54 tables, 56 migrations)
+ Telegram bot + background worker, with AI chat (Groq→Gemini), book-ingestion pipeline (5 sources),
vocabulary/SRS, reviews, gamification, billing (Stripe, mock-capable), RBAC + tenant isolation, and
a 23-tab admin console. Single-owner repo, 8 commits, local-dev/QA ready, not production-hardened
(stress test: single worker, pool limits identified).

## 2. Exact codebase inventory (measured 2026-10-11, commands in §9)

| Area | Measured fact |
|---|---|
| Frontend tree | **832 files** (excl. `node_modules/`, `.next/`) — 418 `.tsx`, 322 `.ts`, rest assets/config |
| Frontend code | **740 TS/TSX files, 91,535 LOC** |
| Backend tree | **916 files** (excl. `.venv/`, `__pycache__`, runtime `data/`) — 851 `.py` + configs |
| Backend code | **851 Python files, 144,459 LOC** |
| **Total code** | **1,591 source files, ≈236,000 LOC** |
| Routes (FE) | **19 pages**: `/`, `/auth`, `/admin`, `/bayan`, `/billing`, `/design-system`, `/discover`, `/explore`, `/library`, `/library/submissions`, `/profile`, `/publish`, `/reader`, `/recommendations`, `/requests`, `/reviews`, `/vocabulary`, `/book/[id]`, `/author/[name]` |
| API surface | **36 router files, 182 decorator ops** (+ def-based health probes + native WS + SSE) ≈ **203 served surface** (reconciled live vs `/openapi.json` in prior run: 202 REST over 170 paths + WS + 5 probes) |
| Database | **54 tables** (domain+infrastructure models), **56 Alembic revisions** (head `0056`) |
| State/i18n (FE) | 16 Zustand stores, **39 production hooks** (+33 hook test files), **34 API modules**, **10 locales** (`ar,en,ur,hi,bn,fr,es,pt,ru,zh`; `en/ar.json` 1,763 lines each) |
| Tests | **269 FE unit files** (2,565 cases last full run, all pass), **38 Playwright e2e specs** (effective-green), **188 BE test files** (2,352 passed last full run), k6 load suite (4 scenarios + runner + baseline) |
| Dependencies | FE 22 prod + 26 dev (Next 16.3.3, React 19, Tailwind v4, Zustand v5, Playwright…); BE 36 prod (FastAPI, SQLAlchemy 2, asyncpg, Alembic, Redis, aiogram, Groq, Stripe, Argon2, OTEL, Sentry…) |
| Infra | 6 compose services (API, bot, worker, migrations, Postgres 15, Redis 7); 3 entrypoints; Dockerfiles for both apps |
| Documentation | **26 living docs** (`docs/` + contract v3.0 + 5 ADRs + CI gates) + 63 archived files + 122-file consolidated `SYSTEM_REPORT.md` + 4 live test reports with evidence (this repo's `*.md` + `.evidence-2026-10-10/` + `.evidence/stress/`) |
| History | 8 commits, single author — founder-built, founder-dependent (valuation discount, §7) |

## 3. Technology stack accounting (all present and verified booting)

Frontend: Next.js 16.3.3 + React 19 + TS 5.7, Tailwind v4, Zustand v5, axios, PWA (service worker,
offline IndexedDB), Sentry, Vercel Analytics. Backend: Python ≥3.11, FastAPI + Uvicorn, SQLAlchemy
async + asyncpg, Alembic, punq DI, Redis 7, Postgres 15, R2-or-local storage, Groq + Gemini
(graceful fallback), Stripe (+mock), Argon2, PyJWT HS256, aiogram bot, pywebpush, Prometheus, OTEL.
Topology: FE `:3000` → API `:8000` (`/api/v1`, Bearer + httpOnly refresh rotation) + WS + SSE +
presigned PUTs; bot `:8080`, worker `:9090`. Security verified in testing: RBAC `require_admin_any`,
tenant fail-closed scoping, nonce CSP, TrustedHost, TOTP 2FA, tiered rate limiting.

## 4. Full capability catalog (every item functionally verified in our test runs)

Auth (register/login/refresh/logout, email verify, password reset, 2FA TOTP + recovery codes, Google +
Telegram login paths, sessions, login history, RBAC roles/permissions, API keys) · Catalogue (14-book
seeded flow, search w/ FTS, detail, licensing, downloads) · Reader (content, progress sync, bookmarks,
notes + anchors, offline) · Discovery (feed, categories, trending) + recommendations engine · Library
(saved/collections/recently-viewed) · Reviews + helpful votes · Book requests · Vocabulary/SRS
(stats/due/import/review) · Bayan AI chat (SSE streaming, conversations, reactions, regenerate) ·
Translate (graceful 503 without keys) · Billing (4 tiers, mock checkout with real checkout URL,
history) · Gamification (check-in → streak/points/achievements, verified round-trip) · Notifications
+ web-push subscribe · Self-publishing + submissions pipeline · Content reports + moderation ·
Admin console (23 tabs: overview/users/requests/bulk-upload/ingest/moderation/audit/admins/roles/
health/services/cache/config/maintenance/control/presence/queue/room/stats/monitoring/reports/backup —
all 200 for admin, all 401 for non-admin) · Telegram bot (13 handlers sharing use cases) · Worker
loops (harvest/purge/refresh/sessions/extraction/backups) · i18n RTL 10 locales + validator ·
PWA install/offline · Tiered billing limits enforced per tenant.

## 5. Scale & quality evidence (why this is worth more than raw LOC)

- Functional: 57/57 screens HTTP 200 across 3 access contexts; ~60 API checks green incl. write
  round-trips; e2e 35 passed/0 failed this cycle (auth 18/18 effective, admin/authz 8/8).
- Quality gates green: tsc, eslint, i18n validator, ruff, mypy (788 files), `next build` (19 routes).
- Docs: contract-first API_CONTRACT v3.0 with file:line catalog, error appendix, ADRs, runbooks —
  buyers pay premiums for documented, modern codebases (2026 micro-SaaS data: 3.9× vs 3.1× profit
  for documented/modern vs legacy).
- Measured limits (honest): optimal ≤25 concurrent users / ~85 rps on 4vCPU single-worker dev box;
  first 500s at 50 (Redis pool 20 — one-line fix); FE dev-SSR slow (prod build required). Not prod.

## 6. Market grounding (2026 sources, USD)

- Build rates: senior dev US $120–250/hr; MENA $55–120 (Saudi $55–95, UAE $60–100); Eastern Europe
  $35–90; South Asia $20–65. Mid-tier agency band $30–49/hr is the 2026 global mode. EdTech platform
  builds in MENA benchmark SAR 75k–500k+ / AED 80k–600k+ by tier — Bayan's measured scope (236k LOC,
  203 endpoints, AI, 10 locales, RTL) sits at the **complex-platform/enterprise** end of those bands.
  Arabic-RTL adds ~15–25% UI cost; AI features ~10–20%; compliance/architecture overhead similar.
- Transaction multiples (micro-SaaS 2026, 247–651 deals): **2–3.5× ARR / 2.5–4.5× SDE**, AI premium
  +15–25%, modern-documented premium, founder-dependence discount — **but all require revenue**.
  Bayan has none, so these set the *post-traction* upside frame, not today's price.

## 7. Valuation build-up

**Effort model (calibrated to measured scope):** a 4-person senior team (2 full-stack, 1 backend/AI,
1 frontend/QA) × 14 months ≈ 56 person-months ≈ **≈9,000 hours** to recreate faithfully (incl.
tests, i18n, docs, bot, worker — justified by 1,591 files / 236k LOC / 203 endpoints / 38 e2e specs).

| Build geography (blended 2026 rate) | Replacement cost |
|---|---|
| South Asia ≈ $38/hr | ≈ **$340,000** |
| Eastern Europe ≈ $60/hr | ≈ **$540,000** |
| MENA (home market) ≈ $75/hr | ≈ **$675,000** |
| US/EU ≈ $150/hr | ≈ **$1,350,000** |

**Adjustments to reach fair tech-asset value:** +AI/RTL/docs premium already embedded in the effort
model (AI chat, 10 locales, 2,800+ tests, contract-grade docs are *in* the 9,000h); **−30–50%
pre-revenue discount** (no ARR/users/traction — buyer pays for technology, not a business);
**−founder-dependence discount** (single author, 8 commits — buyer needs transition support);
**−prod-hardening** (pools/workers/build — small, quantified fixes). Net: **≈45–65% of central
replacement cost**.

## 8. Verdict — price and investment framing (USD; ×3.75 for SAR)

| Scenario | Value | Buyer / case |
|---|---|---|
| Conservative (floor) | **$180,000 (≈ SAR 675k)** | Asset sale, as-is, minimal transition |
| **Base (fair value)** | **$300,000 (≈ SAR 1.13M)** | Tech-asset sale with docs + transition support |
| Optimistic | **$450,000 (≈ SAR 1.69M)** | Buyer with Arabic-edtech distribution (cross-sell premium) |
| Strategic upside | **up to ≈ $600,000 (≈ SAR 2.25M)** | Publisher/edtech strategic + acqui-hire dynamics (rare, per 2026 data) |

**For investment (not sale):** as a pre-seed package (working product + tests + docs + Arabic moat),
a **$1.2M–$2.0M post-money** framing is defensible *conditional* on founders + 6-month milestones
that 10× the multiple: 1,000 registered users + first paying tenants (unlocks 2–3× ARR pricing),
prod hardening (pools/workers/build — days of work), and one distribution partnership. Suggested
raise **$150k–$250k for 10–15%**, tranched to those milestones. Without traction, do not price on
revenue multiples — price the asset, fund the traction.

**Biggest value levers before any sale/raise:** ship production hardening (single-worker/pool fixes
are cheap and remove the only red flag in diligence) · add 3 months of usage metrics + first
revenue (moves pricing from discounted asset to 2–3× ARR) · record a founder-transition package
(removes the dependence discount).

## 9. Method note & sources

Counts: `find` (excl. `node_modules/.next/.venv/__pycache__/runtime data`), `wc -l`, `grep -c`
decorators/`__tablename__` (54 distinct in domain+infrastructure), router/page/test file listings —
all re-run 2026-10-11. Functionality: repo's STRESS/FINAL/DETAILED reports + evidence dirs.
Market: 2026 MENA build-cost and global rate guides (Apptunix, Decipher Zone, Aalpha, Timeline
Digital, Innovation Insight, Techreviewer) and 2026 micro-SaaS transaction datasets (BigIdeasDB
SellSide 615 listings, Acquire.com 3.9× closed-profit median, exit.st 247 deals, FirstPass/Flippa).
Round figures are ranges by design; buyer diligence will move within them, not outside them.
