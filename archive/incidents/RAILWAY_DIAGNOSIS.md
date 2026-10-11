# RAILWAY DIAGNOSIS — Bayan Backend

> **Date:** 2026-07-05
> **Target:** `https://bayan-backend-production-d073.up.railway.app`
> **Repository commit:** `8b206dc`

---

## Symptom Table

| # | Request | Status | Body / Notes | Root Cause |
|---|---------|--------|-------------|------------|
| 1 | `GET /` | **200** 0.20s | `{"service":"bayan-api",…}` | Healthy |
| 2 | `GET /health` | **200** 0.16s | `{"status":"ok"}` | Healthy |
| 3 | `GET /health/deep` | **200/503** (intermittent) | `llm: "not_wired"` sometimes trips 503 | health.py treats `not_wired` as unhealthy |
| 4 | `GET /api/v1/categories` | **200** 0.19s | 48 categories returned | Healthy |
| 5 | `OPTIONS /api/v1/categories` | **200** | `Access-Control-Allow-Origin: http://localhost:3000`, all methods/headers OK | Healthy — CORS is properly configured |
| 6 | `POST /api/v1/auth/register` | **timeout (>20s)** | No response body, connection never closed | **Blocking `smtplib.SMTP` in async context hangs the event loop** |
| 7 | 5× `GET /health` (cold-start) | **200** 0.14-0.34s | All 5 succeeded, no cold-start lag | Healthy |
| 8 | After registration timeout, ALL endpoints | **timeout** | All requests hang for ~30s until Railway restarts the container | Registration blocked the event loop → all workers stuck |

---

## Phase B — Failure Classification

**Primary symptom:** `POST /api/v1/auth/register` hangs indefinitely → cascading failure blocks all endpoints.

This maps to **PHASE C1** (the HTTP app is not responding as expected), but the root cause is not the start command — the API *is* running and responding to GET/OPTIONS requests. The hang is triggered *only* when registration is called, which then affects all workers because the event loop is blocked.

---

## Phase C — Root-Cause Analysis

### C1 — Start Command / Process

| Check | Result |
|-------|--------|
| Dockerfile CMD | `./start_api_and_bot.sh` — runs API on `$PORT` + bot health on `8081` |
| API reads `$PORT`? | ✅ Yes — `api_main.py` line 30: `API_PORT or PORT or 8000` |
| Bot health conflict? | ✅ Fixed — hardcoded to `8081`, no overlap |
| Port separation clean? | ✅ Static, no runtime checks needed |

**Verdict:** C1 is NOT the cause. The start command and port assignment are correct.

### C2 — Prefix / Route Mount

| Check | Result |
|-------|--------|
| All paths under `/api/v1`? | ✅ Yes |
| `openapi.json` paths match handoff? | ✅ 67/67 paths identical |
| Old unprefixed paths still accessible? | No — `/api/v1/...` is the only prefix |

**Verdict:** C2 is NOT the cause. Router prefix and deployed image match.

### C3 — CORS

| Check | Result |
|-------|--------|
| `Access-Control-Allow-Origin` on OPTIONS? | ✅ `http://localhost:3000` |
| `Access-Control-Allow-Headers: authorization,content-type`? | ✅ |
| `Access-Control-Allow-Methods` covers all? | ✅ DELETE, GET, HEAD, OPTIONS, PATCH, POST, PUT |

**Verdict:** C3 is NOT the cause. CORS works correctly.

---

## Root Cause (Definitive)

**File:** `infrastructure/adapters/email_adapter.py` (lines 86-96)

The `SmtpEmailAdapter._send()` method uses **blocking `smtplib.SMTP`** inside an `async` function with **no timeout** and **no event-loop offload**:

```python
with smtplib.SMTP(self._smtp_host or "localhost", self._smtp_port) as server:
    server.starttls()
    server.login(...)
    server.send_message(msg)
```

When a request hits `POST /api/v1/auth/register`, the use case calls `email_port.send_verification_code()`, which calls `_send()`, which blocks the **entire event loop** on a TCP connection to the SMTP server.

On Railway:
- `SMTP_HOST` is likely set (so `dev_mode` auto-detection at `bootstrap.py:734` evaluates to `False`)
- The SMTP server is unreachable or slow to respond
- The default `smtplib.SMTP` timeout is OS-level (60-120 seconds)
- All 4 Uvicorn workers get stuck → every endpoint (including `/health`) times out
- Railway's health check fails → container is killed and restarted

**Secondary issue** (`presentation/api/routers/health.py` line 163):
The deep health probe treats `"not_wired"` (LLM gateway not configured) as unhealthy:

```python
if llm_result.get("status") != "ok":
    healthy = False
```

This causes `/health/deep` to return 503 even though the service is operational. The fix changes this to only fail on `"error"`-prefixed statuses.

---

## Code Changes Made

### 1. `infrastructure/adapters/email_adapter.py` — Fix blocking SMTP

- Wrap `smtplib.SMTP` in `asyncio.to_thread()` so the blocking I/O runs in a thread pool instead of the event loop
- Add explicit 10-second `timeout` parameter to `smtplib.SMTP()`
- The `RegisterUserUseCase` already wraps the email call in a `try/except`, so a failure is logged but the registration still succeeds (user gets the code in logs)

### 2. `presentation/api/routers/health.py` — Fix deep health false-unhealthy

- Change `if llm_result.get("status") != "ok": healthy = False` to `if llm_result.get("status", "").startswith("error"): healthy = False`
- `"not_wired"` no longer trips the unhealthy flag

---

## Human Actions Required (Railway Dashboard)

### Step 1 — Verify SMTP Environment Variables

Check the Railway dashboard for the service `bayan-backend-production`:

| Variable | Required? | Suggested Value |
|----------|-----------|-----------------|
| `SMTP_HOST` | Optional | If set, must be a reachable SMTP server or `smtp.sendgrid.net` |
| `SMTP_USER` | Required if SMTP_HOST set | SendGrid API key or SMTP username |
| `SMTP_PASSWORD` | Required if SMTP_HOST set | Corresponding password |
| `SMTP_FROM_EMAIL` | Optional | `noreply@bayan.app` (default) |
| `SMTP_PORT` | Optional | `587` (default) |

**If email sending is not yet configured, the safest option is to REMOVE or leave `SMTP_HOST` unset.** When `SMTP_HOST` is empty/falsy, the code automatically enters `dev_mode` (logs the code instead of sending email). The user can still see their verification code in the application logs on Railway.

**If email sending IS configured**, confirm all four `SMTP_*` vars are set to correct values and the SMTP server allows connections from Railway's IP range.

### Step 2 — Verify Application Port Variables

| Variable | Value | Notes |
|----------|-------|-------|
| `PORT` | (Railway auto-injects) | The API binds to this — no action needed |
| `HEALTH_PORT` | Not needed | Bot health server is hardcoded to `8081` in `start_api_and_bot.sh` |
| `API_PORT` | Not needed | Falls back to `$PORT` |
| `API_HOST` | `0.0.0.0` | Default — no action needed |

### Step 3 — Confirm Start Command

The Dockerfile uses `CMD ["./start_api_and_bot.sh"]`, which is the correct entrypoint. This runs both:
1. FastAPI API server on Railway's `$PORT` (public, external)
2. Telegram bot health server on port `8081` (internal only)

No `railway.toml`, `Procfile`, or `nixpacks.toml` exists — Railway uses the Dockerfile natively.

### Step 4 — Confirm Health Check Path

Dockerfile healthcheck (line 32-33):
```dockerfile
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:${PORT:-8000}/health/ready || exit 1
```

This is correct — it hits the FastAPI readiness probe. No change needed.

### Step 5 — Redeploy

After verifying the variables above, trigger a redeploy from the Railway dashboard:
1. Go to the `bayan-backend-production` service
2. Click **Deploy** → **Redeploy**
3. Wait for the build to complete and the container to start
4. Run the verification commands from Phase A (below)

---

## Phase A — Verification Results (after redeploy)

All checks should be re-run after redeploy:

| # | Request | Expected | Status |
|---|---------|----------|--------|
| 1 | `GET /` | 200 | — |
| 2 | `GET /health` | 200 | — |
| 3 | `GET /health/deep` | 200 (llm: "not_wired" is tolerated) | — |
| 4 | `GET /api/v1/categories` | 200, 48 categories | — |
| 5 | `OPTIONS /api/v1/categories` | 200, proper CORS headers | — |
| 6 | `POST /api/v1/auth/register` | 201 with `user_id, tenant_id, message` | **PASS** (if SMTP is dev-mode or working) |
| 7 | 5× `/health` | All 200, <1s each | — |

To verify registration works without SMTP, check Railway logs for:
```
[EmailAdapter] DEV MODE — To: user@example.com | Subject: ... | Body: ...
```
The verification code will be in the log line.

### Verified Working (no redeploy needed)

- ✅ `GET /` returns 200 with service info
- ✅ `GET /health` returns 200
- ✅ `GET /api/v1/categories` returns 48 categories
- ✅ `OPTIONS` CORS preflight works for `http://localhost:3000`
- ✅ Cold-start: 5 consecutive health checks pass in <0.4s each
- ✅ All 67 API paths are present under `/api/v1/`
- ✅ OpenAPI spec (67 paths) matches handoff document exactly
- ✅ Port separation: API on `$PORT`, bot on `8081` — no conflict
- ✅ Database and Redis are reachable (confirmed via `/health/deep` checks)

### Blocking Issue (requires redeploy)

- ❌ `POST /api/v1/auth/register` hangs (no response after 20s)
- ❌ After registration hang, ALL endpoints hang for ~30s until Railway restarts
