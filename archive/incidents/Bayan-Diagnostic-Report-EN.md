# Comprehensive Diagnostic Report — Bayan Library System

**Date:** July 19, 2026
**Scope of audit:** Full source code of the frontend (Next.js) and backend (FastAPI), both deployed on Railway
**Issues under investigation:**
1. Google sign-in fails with the message "No response from server"
2. The user does not appear as a super admin despite adding their email to the `SUPER_ADMIN_EMAILS` variable on Railway

---

# Section One: Frontend (Next.js)

## 1. What exactly happens (step-by-step trace)

When you tap "Continue with Google", the flow proceeds in this order:

1. The hook `lib/hooks/use-google-signin.ts` builds a Google OAuth URL using the implicit flow (`response_type=id_token`) and redirects the browser to `accounts.google.com` with `redirect_uri = https://your-site/auth`.
2. This step **actually succeeds** in your case — the proof is that you return to the `/auth` page — because `NEXT_PUBLIC_GOOGLE_CLIENT_ID` is read **at runtime on the server side** in `app/auth/page.tsx` (the page is marked `force-dynamic` and passes the client ID down as a prop), so it is unaffected by the build-time problem described below.
3. You return from Google to `/auth#id_token=...`, where the code in `app/auth/page.client.tsx` extracts the token from the URL hash and calls `googleLogin(idToken)`.
4. `googleLogin` in the store calls `apiClient.post('/auth/google', ...)` from `lib/api/auth.ts`.
5. The axios client in `lib/api/client.ts` sends the request to `API_BASE_URL`, defined in `lib/api/constants.ts`.
6. **This is where everything fails** — the request never reaches any server, so axios returns an error with `status = 0`, which line 269 of `client.ts` maps to the exact message you see:

```ts
case 0:
  return new ApiError(ErrorCode.NETWORK_ERROR, 0, message || 'No response from server')
```

**Technical meaning of the message:** the browser received no HTTP response at all (not a 400, not a 401, not a 500). In other words, the problem is not the Google token and not the backend logic — the request **never left toward the correct server in the first place**.

## 2. The exact fault (root cause)

### The core fault: the API URL was never baked into the build

`lib/api/constants.ts` defines:

```ts
export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000/api/v1'
```

In Next.js, every `NEXT_PUBLIC_*` variable used in browser code is **string-inlined into the JavaScript bundles at the moment `pnpm build` runs** — not when the container starts. Inspecting the frontend `Dockerfile`, the builder stage **contains no `ARG` or `ENV` line for these variables at all**:

```dockerfile
# Current state — no ARG whatsoever
FROM node:22-alpine AS builder
WORKDIR /app
...
COPY . .
ENV NEXT_TELEMETRY_DISABLED=1
RUN pnpm build          # ← runs while NEXT_PUBLIC_API_BASE_URL is empty
```

On Railway, when building with a Dockerfile, service variables **do not enter the build stage unless they are declared with `ARG` inside the Dockerfile**. The inevitable result:

- `NEXT_PUBLIC_API_BASE_URL` was empty at build time (even if you set it in Railway).
- The code fell back to the default `http://localhost:8000/api/v1`.
- Your phone opens an https page and the browser tries to send the request to `localhost` (i.e., to the phone itself!) over unencrypted http — the connection is refused instantly (no local server exists, plus mixed-content blocking).
- Result: `status = 0` → **"No response from server"**, immediately and with no delay — which matches the behavior on your screen exactly.

### Accompanying fault #1: the CSP will block the connection even after the URL is fixed

`next.config.mjs` builds the Content-Security-Policy header and adds the API origin to `connect-src` **based on the same variable at build time**:

```js
const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL || ''
// ...
`connect-src 'self' https://api.telegram.org${apiOrigin ? ` ${apiOrigin}` : ''} wss: ws:`
```

Since the variable was empty at build time, the current CSP allows only `'self'` — meaning the browser will block any request to the backend domain **even if we correct the URL**, and the same error message will appear. That is why the fix must happen at the build level, not merely by adding a variable.

### Side note (not the cause of the current outage)

The hook `use-google-signin.ts` generates a `nonce` and sends it to Google, but nothing ever verifies it later (neither frontend nor backend). It does not break the system, but it weakens protection against token replay and should be addressed later.

## 3. Consequences of the fault

- **All** frontend requests to the backend (not just Google sign-in) go to `localhost` — email login, registration, book fetching… everything fails with the same message from any external device.
- Google sign-in completes the entire journey and then fails at the very first real contact with the server.
- The user is returned to the welcome screen with the red banner "No response from server".

## 4. How to fix it (precise steps)

**Step 1 — Edit the frontend Dockerfile.** Add the following lines in the builder stage **before** `RUN pnpm build`:

```dockerfile
FROM node:22-alpine AS builder
WORKDIR /app
RUN corepack enable && corepack prepare pnpm@latest --activate
COPY --from=deps /app/node_modules ./node_modules
COPY . .

# ── Required addition ──
ARG NEXT_PUBLIC_API_BASE_URL
ARG NEXT_PUBLIC_GOOGLE_CLIENT_ID
ENV NEXT_PUBLIC_API_BASE_URL=$NEXT_PUBLIC_API_BASE_URL
ENV NEXT_PUBLIC_GOOGLE_CLIENT_ID=$NEXT_PUBLIC_GOOGLE_CLIENT_ID
# ──────────────────────

ENV NEXT_TELEMETRY_DISABLED=1
RUN pnpm build
```

**Step 2 — Frontend service variables on Railway:**

```
NEXT_PUBLIC_API_BASE_URL=https://<your-backend-service-domain>.up.railway.app/api/v1
NEXT_PUBLIC_GOOGLE_CLIENT_ID=xxxxxxxx.apps.googleusercontent.com
```

Two details matter: the URL must end with exactly `/api/v1` (the backend mounts all its routers under this prefix in `app.py`), and there must be no trailing slash.

**Step 3 — Google Cloud Console settings.** In the OAuth Client page:
- Authorized JavaScript origins: `https://<your-frontend-domain>.up.railway.app`
- Authorized redirect URIs: `https://<your-frontend-domain>.up.railway.app/auth`

**Step 4 — Most important: a full frontend Redeploy (rebuild).** A plain Restart accomplishes nothing, because the values are baked into the JS bundles during the build. Push the Dockerfile change, then redeploy so the build runs with the new variables.

**Verifying the fix:** open the site from your phone and try Google sign-in. For a technical check: the console log `[Auth:GoogleLogin]` prints `apiBaseUrl` — it must show the Railway domain, not localhost.

---

# Section Two: Backend (FastAPI)

## 1. What exactly happens

### a) The Google sign-in side

The endpoint is `POST /api/v1/auth/google` in `presentation/api/routers/auth_router.py`, and it depends on `LoginWithGoogleUseCase`, which is wired in `infrastructure/bootstrap_auth.py` **conditionally**:

```python
if auth_settings.GOOGLE_OAUTH_CLIENT_ID:
    result.google_oauth_adapter = GoogleOAuthAdapter(client_id=...)
else:
    result.google_oauth_adapter = None
    logger.warning("[Bootstrap] GOOGLE_OAUTH_CLIENT_ID not set — Google login disabled.")
```

If the use case is not wired, the endpoint responds with a 503 (UNAVAILABLE). In other words, **the backend itself fully disables Google sign-in** unless the `GOOGLE_OAUTH_CLIENT_ID` variable is set.

### b) The CORS side

In `config/settings.py`, in production the default CORS origin list is **completely empty** — every cross-origin request is rejected:

```
Priority:
1. API_CORS_ORIGINS (if set)
2. RAILWAY_FRONTEND_URL (if set)
3. In production with neither set: empty list → total denial
```

Since the frontend and backend live on different Railway domains, any request from the frontend will fail its preflight and also surface to the user as `status = 0` — the same "No response from server" message. **This is a second, independent blocker that must be removed even after the frontend fix.**

### c) The super-admin side — how the mechanism actually works in the code

The responsible file is `infrastructure/web_admin_seeder.py` with its function `ensure_super_admin_emails`, which works as follows:

1. It reads `SUPER_ADMIN_EMAILS` (a comma-separated list of emails, normalized to lowercase).
2. It is invoked in exactly two places: **at server startup** (`bootstrap_repos.py`) and **after email verification** (a hook inside `ConfirmEmailUseCase`, wired in `bootstrap_auth.py`).
3. For each email: it looks up a user account via `get_by_email` — if no account exists with that email, it silently skips (logging only an INFO line).
4. **Strict security invariant:** if the account exists but `email_verified = False`, it skips as well (with a WARNING).
5. When both conditions hold: it auto-creates the `super_admin` role if missing, seeds it with 11 permissions (`admin.stats`, `admin.users`, `admin.books`, `admin.system`, `admin.billing`, `admin.backup`, `admin.settings`, `admin.audit`, `admin.requests`, `admin.maintenance`, `admin.monitoring`), then assigns the role to the user.
6. The frontend, in `lib/hooks/use-is-admin.ts`, calls `GET /api/v1/permissions` and treats the user as admin if they hold any permission starting with `admin.` — so once the assignment succeeds, the admin panel appears automatically.

This mechanism on its own is **well-written and secure**. However…

## 2. The exact fault: a gap that blocks super admin via a Google account

I traced the account-creation path on first Google sign-in:

1. `login_with_google_use_case.py` verifies the Google token — and the token genuinely contains `email` and `email_verified=True` from Google (both present in `GoogleUserData` inside `oauth_port.py`).
2. But the code **completely discards the email** and passes only `google_sub` and `display_name`:

```python
resolve_result = await self._resolve_identity(ResolveIdentityInput(
    provider="google",
    provider_identity=google_data.google_sub,
    display_name=display_name,      # ← no email here at all
))
```

3. `ResolveIdentityUseCase` creates the user via `User.new()`, which — per the documented security rule H-007 in `domain/entities/user.py` — creates the account **with no email** and `email_verified=False`.

**The decisive consequence:** your Google-created account exists in the database **with no stored email at all**. So when the seeder runs and searches with `get_by_email("your-email")`, it gets `NOT_FOUND` and logs:

```
[WebAdminSeeder] SKIP — no account found for email=... (user has not registered yet).
```

**So the direct answer to your question is: yes, there is a fault that prevents you from appearing as a super admin.** Adding your email to `SUPER_ADMIN_EMAILS` on Railway **will never make you a super admin** as long as your account was created via Google only, because the link between the Google account and the listed email simply does not exist in the database — a clear design gap between the OAuth path and the super-admin path.

## 3. Consequences

- The `SUPER_ADMIN_EMAILS` variable works exclusively for accounts registered **with email and password** and then verified.
- Any system owner who relies solely on Google sign-in will never get the admin panel, with no visible error whatsoever — the failure is silent and appears only in the server logs.
- The admin panel in the frontend stays hidden from you because `GET /permissions` returns a list with no `admin.*` permission.

## 4. How to fix it

### Immediate fix (no code changes) — the practical path to become super admin now

1. In the **backend** service variables on Railway (not the frontend), add — with these exact names:

```
SUPER_ADMIN_EMAILS=your.email@gmail.com
API_CORS_ORIGINS=https://<your-frontend-domain>.up.railway.app
GOOGLE_OAUTH_CLIENT_ID=xxxxxxxx.apps.googleusercontent.com
```

2. After the frontend fix, register a new account via the **"Continue with email"** button using the exact same email listed in the variable (matching is done on the full string — beware of Gmail dots and aliases).
3. A point in your favor I found in the code: in `bootstrap_auth.py`, if SMTP settings are not configured, registration runs with `auto_verify=True`, meaning the email is considered verified immediately upon registration, with no verification message.
4. Two scenarios from here:
   - **SMTP not configured:** your account is verified instantly, but the hook is not invoked on this path — restart the backend service once (Restart) so the startup seeder runs and elevates you.
   - **SMTP configured:** you receive a verification code, and the moment you confirm it, the hook fires and elevates you to super admin **immediately**, no restart needed.
5. Check the backend logs — you should see:

```
[WebAdminSeeder] Processing 1 email(s) for super_admin elevation: your.email@gmail.com
[WebAdminSeeder] SUCCESS — email=... elevated to super_admin.
```

6. Sign into the frontend with this account and the admin panel will appear. Later, you can link Google sign-in to the same account via the identity-linking feature already in the system (`link_identity_use_case`), so either method logs you into the same elevated account.

### Root-cause fix (code change — closes the gap permanently)

The goal: on Google sign-in, if Google attests the email is verified (`email_verified=True` in its signed token), store the email on the account, mark it verified, then invoke the seeder for it. Trusting Google's verification is safe and does not violate rule H-007, because Google has already verified ownership of the email. The touch points:

1. **`resolve_identity_use_case.py`:** add `email: str | None` and `email_verified: bool` fields to `ResolveIdentityInput`, and when creating a new user with a verified email, persist the email with `email_verified=True`.
2. **`login_with_google_use_case.py`:** pass `google_data.email` and `google_data.email_verified` into the call, handling the case where the email conflicts with an existing account (merge or reject, per your policy).
3. **Same file, after a successful resolve:** if the email is in `SUPER_ADMIN_EMAILS`, call `ensure_super_admin_emails` for it — following the same pattern as the hook that already exists on email confirmation.

With this change, your very first Google sign-in with the email listed in the variable makes you a super admin directly.

---

# Final Summary

| Item | Fault | Fix |
|---|---|---|
| Frontend — "No response from server" | `NEXT_PUBLIC_API_BASE_URL` was never baked into the build (no ARG in the Dockerfile) → requests go to localhost, and the CSP blocks any other origin | Add ARG/ENV in the Dockerfile + set both variables on Railway + full rebuild |
| Backend — Google disabled | Without `GOOGLE_OAUTH_CLIENT_ID`, the path is disabled and returns 503 | Set the variable with the same client ID |
| Backend — CORS | Empty by default in production → all cross-origin requests denied | Set `API_CORS_ORIGINS` to the frontend domain |
| Backend — Super admin | Google accounts are created with no email → the seeder can never find you | Immediately: register with email + verify + restart. Root fix: persist Google's verified email and invoke the seeder on sign-in |

Recommended execution order: (1) edit and push the frontend Dockerfile, (2) set the variables on both services, (3) configure Google Console, (4) redeploy both services, (5) register with email then restart the backend, (6) verify the logs and the admin panel.
