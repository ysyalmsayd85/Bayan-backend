# DEPLOYMENT REPORT — Running Bayan on a real server: setup, process, and where to host

Date: 2026-10-11 (UTC). Basis: the repo's own deploy artifacts (`docker-compose.yml`,
both `Dockerfiles`, `docs/05-operations/deploy.md`, `.env.example`, `RESTORE_RUNBOOK.md`),
the Jul 2026 Railway outage postmortem in-tree, our live test evidence, and current 2026
hosting prices. **Bottom line: one 4vCPU/8GB VPS (≈€8.50/mo) runs the whole stack via
`docker compose up`; the only hard rule is passing frontend `--build-arg`s at image build time.**

---

## 1. What gets deployed (topology)

`docker-compose.yml` (backend root) defines 6 services on one internal network:

| Service | Image/command | Ports | Limits | Notes |
|---|---|---|---|---|
| `migrations` | backend image, `scripts/run_migrations.py` | none | 512m / 0.5 CPU | runs first; others wait (`service_completed_successfully`) |
| `bayan-api` | `python -m entrypoints.api_main` | `8000` | 1G / 2 CPU, `API_WORKERS=4` default | healthcheck `GET /health/ready` |
| `bayan-bot` | `python -m entrypoints.bot_main` | `8080` | 512m / 0.5 CPU | Telegram polling; needs `BOT_TOKEN`, else stays idle |
| `bayan-worker` | `python -m entrypoints.worker_main` | `9090` | 1G / 1 CPU | harvest/purge/sessions/extraction/**scheduled `pg_dump` backups** |
| `postgres` | `postgres:15-alpine`, `max_connections=200` | **none (internal only)** | volume `postgres_data` | password **required** (`POSTGRES_PASSWORD`) |
| `redis` | `redis:7.4-alpine`, AOF everysec, **password required** | **none (internal only)** | volume `redis_data` | `REDIS_PASSWORD` required or compose refuses to start |

Frontend: separate `node:22-alpine` 3-stage build → standalone `server.js` on `:3000`
(healthcheck included). It is *not* in the backend compose file — deploy it as a second
container/service on the same host (or any static/Node host) pointing at the API URL.

Measured footprint (our stress run, single API worker): API ~360–640 MB RSS; FE ~850 MB RSS
(dev server; prod standalone is far leaner); PG ~80 MB; Redis ~7 MB. The compose limits above
(2.5 GB total caps) fit comfortably in 4 GB RAM with headroom; 8 GB is the comfort pick.

## 2. Step-by-step setup on a fresh server (Ubuntu 24.04)

**0. Provision:** 1 VPS (sizing §4), SSH key login, firewall `22/80/443` only, DNS `A` records
(`app.example.com`, `api.example.com`) → server IP (preferably behind Cloudflare DNS/CDN).

**1. Install Docker:** `curl -fsSL https://get.docker.com | sh` (compose plugin included);
verify `docker compose version`.

**2. Get the code:** `git clone <repo> && cd Bayan-backend-main/Bayan-backend-main`
(and the frontend tree beside it).

**3. Backend `.env` (copy `.env.example`, set production values — the ones that bite):**
`ENVIRONMENT=production` · `COOKIE_SECURE=true` · `DATABASE_URL=postgresql+asyncpg://postgres:<strong>…</strong>@postgres:5432/bayan`
(note hostname `postgres`, not localhost, inside compose) · `REDIS_URL=redis://:…@redis:6379/0` ·
`POSTGRES_PASSWORD` + `REDIS_PASSWORD` (strong, unique) · `JWT_SECRET_KEY` + `AUDIT_HMAC_KEY`
(random 64-hex: `openssl rand -hex 32`) · `TOTP_ENCRYPTION_KEY` (**required in production**,
32 bytes hex — dev falls back to base64, prod must not) · `CORS_ORIGINS=https://app.example.com`
(exact FE origin) · `ADMIN_ID` (Telegram id) + `SUPER_ADMIN_EMAILS=you@example.com` (web admin —
set *before* first boot so the seeder elevates you) · `BOT_TOKEN` (or bot idles) ·
Google OAuth trio (or Google login stays off) · `SMTP_*` (or email auto-verifies, dev behavior) ·
`GROQ_API_KEY` and/or `GEMINI_API_KEY` (or AI chat answers via degraded fallback) · Stripe live
keys + `BILLING_MOCK_BILLING_ENABLED=false` · `STORAGE_BACKEND=r2` + `R2_*` creds (local disk
works but does not survive host loss — §5) · `API_WORKERS=4` · `TRUSTED_PROXY_COUNT=1` (behind
proxy, §3) · `SENTRY_DSN` + `ADMIN_API_KEY` + `EXPOSE_API_DOCS=false` (default; `true` only to
export the contract).

**4. Build + start backend:** `docker compose up -d --build` — migrations run automatically
before api/bot/worker. Check `docker compose ps` (all healthy) and
`curl https://api.example.com/health/ready` → `{"status":"ok",…}`.

**5. Build the frontend — THE critical step (Jul 2026 outage lesson):** `NEXT_PUBLIC_*` values are
**baked into JS at `pnpm build`**, not read at runtime. The builder stage declares 32 `ARG`s; any
deploy that builds without them reproduces the outage (empty API URL + broken CSP). Build with,
at minimum:
`docker build --build-arg NEXT_PUBLIC_API_BASE_URL=https://api.example.com/api/v1 --build-arg NEXT_PUBLIC_ENV=production --build-arg NEXT_PUBLIC_SITE_URL=https://app.example.com …`
(confirm the **`/api/v1` suffix**), then run the standalone image on `:3000`.

**6. Reverse proxy + TLS in front of both:** Caddy (automatic Let's Encrypt, ~5 lines) or
Nginx + certbot. Proxy `app.example.com → :3000`, `api.example.com → :8000`; the apps'
healthchecks give you ready-made upstreams/monitors.

**7. Smoke test prod:** open the site → register → login → open `/admin` (you're super-admin via
step 3) → `GET /health/ready` + one `POST /billing/checkout` (mock off → real provider).

**8. Updates:** `git pull` → rebuild changed image(s) → `docker compose up -d` (migrations
re-run, idempotent) → re-run step 7. Rollback: previous image tag + `alembic downgrade` only if
a migration must be reversed (back up first).

## 3. Production gotchas found in-tree (do not skip)

1. **FE env bake (outage-class):** §2 step 5. Symptom of getting it wrong: Google sign-in "No
   response", API calls to empty host. Checklist lives in `docs/05-operations/deploy.md` §2.
2. **Cookie vs TLS:** `COOKIE_SECURE=true` requires HTTPS end-to-end (proxy must terminate TLS
   correctly, else sessions break silently).
3. **CORS + CSP must agree:** `CORS_ORIGINS` (backend) and baked `NEXT_PUBLIC_API_BASE_URL` +
   CSP `connect-src` (frontend) must name the exact same `https://api…` origin.
4. **Bot is optional, worker is not:** worker owns session purge + `pg_dump` backups; bot idles
   without `BOT_TOKEN` — safe to keep running.
5. **Stale guide entries (do not follow):** `python -m scripts/backfill` (script doesn't exist),
   `ADMIN_ID` as the only admin path (use `SUPER_ADMIN_EMAILS` for web), Railway URLs as targets.

## 4. Where to deploy (recommendation + sizing)

Measured need: our 4vCPU dev box was optimal to ~25 concurrent users on a *single* API worker;
compose ships **4 workers** with CPU/RAM caps, so one modest VPS carries launch traffic.

| Use case | Spec | Pick |
|---|---|---|
| Minimum viable prod | 2 vCPU / 4 GB / 40 GB | Hetzner CX22 ≈ **€4.2/mo**, or DO Basic 4GB $24/mo |
| **Recommended (best value)** | **4 vCPU / 8 GB / 80 GB** | **Hetzner CX32 ≈ €8.3/mo** + Cloudflare free (DNS/CDN/TLS) |
| MENA-latency priority | same spec in-region | AWS Bahrain (`me-south-1`) / UAE cloud / Lightsail — 3–5× the Hetzner price, ~80–120ms saved for Gulf users |
| Managed-everything | PaaS | Railway/Render/Fly ($5–30/mo at small scale, usage-metered; note Railway hosted the Jul 2026 bake outage — the `--build-arg` rule still applies there) |

**Verdict: Hetzner CX32 (Nuremberg/Falkenstein; US Ashburn if audience is stateside) + Docker
Compose + Caddy + Cloudflare.** Reasons: native compose + persistent volumes (PaaS charges
$0.15–0.25/GB for disks), ~60% cheaper than DigitalOcean for equal specs, 20 TB traffic pooled
(book downloads are heavy), €20 new-account credit, one evening of setup. Add managed Postgres
(Hetzner ~€14/mo / DO $15/mo) and R2 object storage only when books outgrow local disk or when
you need multi-host failover — not on day one. Backups: worker `pg_dump -Fc` loop
(`BACKUP_ENABLED`, 6h default, `verify_backup` per dump) writing to a volume + nightly offsite
copy (`rclone` to R2/S3); run the `RESTORE_RUNBOOK.md` restore drill once (its live-restore
checkbox is still open upstream). Total day-one bill: **≈ €8.50/mo + domain (~$12/yr)**,
all-in with free TLS/CDN/monitoring via Cloudflare + `/metrics` + Sentry.

## 5. What NOT to do

- Don't build the FE image without `--build-arg`s (§2.5) — the known outage.
- Don't use `STORAGE_BACKEND=local` as the forever plan — fine for launch, move book blobs to R2
  before the disk fills (code path already exists, it's an env flip + creds).
- Don't expose Postgres/Redis ports to the internet — compose already keeps them internal; keep it.
- Don't run `pnpm dev` in production (our stress numbers prove dev-SSR is ~50× slower than what
  the standalone build serves).
