# Bayan — Frontend/Backend Communication Report

## 1. Architecture Overview

```
┌──────────────────────────────────────────────────────────────────────┐
│                        Browser (Next.js 16)                          │
│                                                                      │
│  ┌─────────┐   ┌──────────┐   ┌───────────┐   ┌─────────────────┐  │
│  │  React   │──▶│ Zustand  │──▶│  Axios    │──▶│  API Modules    │  │
│  │  Hooks   │   │  Stores  │   │  Client   │   │  (26 modules)   │  │
│  └─────────┘   └──────────┘   └─────┬─────┘   └────────┬────────┘  │
│                                      │                   │          │
│                                      ▼                   ▼          │
│                            ┌─────────────────────────────────┐      │
│                            │  Token: In-Memory (access)      │      │
│                            │         sessionStorage (refresh) │      │
│                            └─────────────────────────────────┘      │
└────────────────────────────────┬─────────────────────────────────────┘
                                 │ HTTP/HTTPS + WebSocket
                                 │
┌────────────────────────────────▼─────────────────────────────────────┐
│                     Backend (FastAPI + Uvicorn)                       │
│                                                                      │
│  ┌──────────┐   ┌──────────────┐   ┌─────────────┐   ┌───────────┐ │
│  │  Routers │──▶│  Use Cases   │──▶│   Adapters  │──▶│   DB/Ext  │ │
│  │ (REST)   │   │  (Business)  │   │(JWT,OAuth..)│   │(PG,Redis) │ │
│  └──────────┘   └──────────────┘   └─────────────┘   └───────────┘ │
│                                                                      │
│  API Base: /api/v1                                                   │
│  Port: 8000 (default)                                                │
└──────────────────────────────────────────────────────────────────────┘
```

## 2. Communication Methods

### 2.1 REST API (Primary)

- **Protocol**: HTTP/HTTPS
- **Base URL (Frontend config)**: `NEXT_PUBLIC_API_BASE_URL` — defaults to `http://localhost:8000/api/v1`
- **Backend mount**: All routes under `/api/v1`
- **Request format**: JSON (`Content-Type: application/json`)
- **Response format**: JSON
- **Auth mechanism**: JWT Bearer tokens (`Authorization: Bearer <access_token>`)
- **Axios config**: 30s timeout, `withCredentials: false`

### 2.2 WebSocket (Real-time notifications)

- **Endpoint**: `ws[s]://<API_HOST>/ws/{userId}?token=<accessToken>`
- **Purpose**: Real-time push notifications
- **Auth**: Access token as query parameter

### 2.3 Server-Sent Events (Chat streaming)

- **Endpoint**: `POST /chat/send` — returns SSE stream for LLM responses
- **Purpose**: Streaming AI chat responses

## 3. Authentication Flow

### 3.1 Google OAuth Login (the failing flow)

```
User                  Browser/Frontend              Google            Backend
 │                        │                          │                  │
 │  Click "Continue      │                          │                  │
 │  with Google"         │                          │                  │
 ├──────────────────────▶│                          │                  │
 │                        │  Redirect to Google     │                  │
 │                        ├────────────────────────▶│                  │
 │                        │                          │                  │
 │                        │  User authenticates      │                  │
 │                        │  with Google             │                  │
 │                        │◀─────────────────────────┤                  │
 │                        │                          │                  │
 │                        │  Redirect back to        │                  │
 │                        │  /auth#id_token=...      │                  │
 │                        │                          │                  │
 │                        │  Extract id_token        │                  │
 │                        │  from URL hash           │                  │
 │                        │                          │                  │
 │                        │  POST /auth/google       │                  │
 │                        │  { id_token: "..." }     │                  │
 │                        ├───────────────────────────────────────────▶│
 │                        │                          │                  │
 │                        │                          │  Verify token   │
 │                        │                          │  with Google    │
 │                        │                          │  public keys    │
 │                        │                          │                  │
 │                        │                          │  Resolve/create │
 │                        │                          │  user account   │
 │                        │                          │                  │
 │                        │                          │  Issue session  │
 │                        │                          │  + JWT tokens   │
 │                        │                          │                  │
 │                        │  ◀─────────────────────────────────────────┤
 │                        │  { access_token,                             │
 │                        │    refresh_token,                            │
 │                        │    user_id,                                  │
 │                        │    tenant_id, ... }                          │
 │                        │                          │                  │
 │  Redirect to /         │                          │                  │
 │◀───────────────────────┤                          │                  │
```

### 3.2 Email/Password Login

```
POST /auth/login
Request:  { email: string, password: string }
Response: { access_token, refresh_token, user_id, tenant_id, ... }
       OR { requires_2fa: true, challenge_token: "..." }
       OR throws VERIFICATION_REQUIRED
```

### 3.3 Token Refresh

```
POST /auth/refresh
Request:  { refresh_token: string }
Response: { access_token, refresh_token, user_id, tenant_id, ... }
```

## 4. Error Response Format

### 4.1 Standard Backend Error

```json
{
  "detail": {
    "detail": "Human-readable error description",
    "code": "ERROR_CODE"
  }
}
```

### 4.2 Error Code Mapping

| Backend Code       | HTTP Status | Frontend Code       | Meaning                     |
|--------------------|-------------|---------------------|-----------------------------|
| NOT_FOUND          | 404         | NOT_FOUND           | Resource not found          |
| CONFLICT           | 409         | CONFLICT            | Duplicate resource          |
| INVALID_INPUT      | 400         | INVALID_INPUT       | Bad request data            |
| PERMISSION_DENIED  | 403         | PERMISSION_DENIED   | Forbidden access            |
| UNAVAILABLE        | 503         | UNAVAILABLE         | Service temporarily down    |
| INTERNAL           | 500         | INTERNAL            | Unexpected server error     |
| UNAUTHENTICATED    | 401         | UNAUTHENTICATED     | Missing/Invalid credentials |
| TOKEN_EXPIRED      | 401         | TOKEN_EXPIRED       | JWT expired                 |
| TOKEN_INVALID      | 401         | TOKEN_INVALID       | JWT malformed/revoked       |
| VERIFICATION_REQUIRED | 422     | VERIFICATION_REQUIRED | Email not verified       |
| RATE_LIMITED       | 429         | RATE_LIMITED        | Too many requests           |
| QUOTA_EXCEEDED     | 429         | QUOTA_EXCEEDED      | Tier limit reached          |
| — (network)        | 0           | NETWORK_ERROR       | No response from server     |

### 4.3 HTTP 0 / Network Error

**What it means**: The browser never received an HTTP response. Possible causes:

1. **CORS preflight failure** — Browser's OPTIONS request was rejected by the backend
   - Fix: Ensure `CORS_ORIGINS` or `ENVIRONMENT=development` is set on the backend
   - Backend must allow the frontend's origin (e.g., `http://localhost:3000`)
   
2. **Backend not running** — The server at `API_BASE_URL` is not accepting connections
   - Fix: Start the backend server on the expected port
   
3. **Wrong API URL** — `NEXT_PUBLIC_API_BASE_URL` points to the wrong address
   - Fix: Set the correct URL in `.env.local`
   
4. **DNS/Network** — Cannot resolve the hostname
   - Fix: Check network connectivity and DNS resolution

## 5. Request/Response Data Formats

### 5.1 Auth Endpoints

#### POST /auth/google
```typescript
// Request
{
  id_token: string        // Google-signed ID token from OAuth redirect
  ip_address?: string     // Optional client IP
}

// Response (200)
{
  access_token: string    // JWT, 15min TTL
  refresh_token: string   // Opaque, 30 day TTL
  token_type: "bearer"
  user_id: string         // UUID
  expires_in: number      // seconds
  tenant_id: string       // UUID
  is_new_user: boolean
}

// Error (503) — Google OAuth not configured on backend
{
  "detail": "UNAVAILABLE",
  "code": "UNAVAILABLE"
}

// Error (401) — Invalid ID token
{
  "detail": { "detail": "...", "code": "TOKEN_INVALID" }
}
```

#### POST /auth/login
```typescript
// Request
{
  email: string
  password: string
}

// Response (success)
{
  access_token: string
  refresh_token: string
  token_type: "bearer"
  user_id: string
  expires_in: number
  tenant_id: string
  is_new_user: boolean
}

// Response (2FA required — status 200)
{
  requires_2fa: true
  challenge_token: string
  user_id: string
}

// Error (422 — email not verified)
{
  "detail": { "detail": "...", "code": "VERIFICATION_REQUIRED" }
}
```

#### POST /auth/refresh
```typescript
// Request
{
  refresh_token: string
}

// Response
{
  access_token: string    // New access token
  refresh_token: string   // Rotated refresh token
  token_type: "bearer"
  user_id: string
  expires_in: number
  tenant_id: string
}
```

#### POST /auth/logout
```typescript
// Request
{
  refresh_token: string
}

// Response
{
  was_revoked: boolean
}
```

### 5.2 User Endpoints

#### GET /users/me
```typescript
// Response
{
  id: string
  email: string
  display_name: string
  avatar_url: string
  language: string
  status: string          // "active" | "pending_deletion" | "banned"
  tenant_id: string
}
```

### 5.3 Book Endpoints

#### GET /books/search?q=&category_id=&page=&page_size=
```typescript
// Response
{
  results: Array<{
    id: number
    title: string
    author: string
    description: string
    tags: string[]
    pub_year: number
    category_id: number
    category_name?: string
    file_url: string
    cover_url?: string
    file_size_mb: number
    views: number
    downloads: number
    rating?: number
    tenant_id?: string
    license?: string
    provenance?: string
  }>
  total: number
  page: number
  page_size: number
  has_next: boolean
  from_scraper: boolean
}
```

#### GET /books/{id}
```typescript
// Response — same as search result item
{
  id: number
  title: string
  author: string
  // ... same fields as above
}
```

### 5.4 General Paginated Response
```typescript
{
  results: T[]
  total: number
  page: number
  page_size: number
  has_next: boolean
}
```

## 6. Frontend Token Management

| Token | Storage | Lifetime | Notes |
|-------|---------|----------|-------|
| Access Token | In-memory (JS variable) | 15 min | Never persisted to disk |
| Refresh Token | sessionStorage | 30 days | Cleared on tab close |
| User profile | localStorage | Until logout | Non-sensitive data only |
| Session cookie | Client-set cookie | Session | Route guard only (middleware) |

### Token Refresh Flow
```
1. Axios interceptor detects 401
2. Check if auth header was present → if not, reject immediately
3. If auth header was present:
   a. Queue request
   b. Call refreshTokens() — POST /auth/refresh
   c. On success → retry original request with new token
   d. On failure → clear tokens, dispatch auth:logout event
4. Token reuse detection → TOKEN_INVALID → force logout
```

## 7. CORS Configuration

### Backend (settings.py)
```python
@property
def cors_origins(self) -> list[str]:
    if self.CORS_ORIGINS:
        return self.CORS_ORIGINS
    origins: list[str] = []
    if self.RAILWAY_FRONTEND_URL:
        origins.append(self.RAILWAY_FRONTEND_URL)
    if self.ENVIRONMENT == "development":
        origins.extend(["http://localhost:3000", "http://127.0.0.1:3000"])
    return origins
```

### Required environment variables for local development:
```
# Backend (.env)
ENVIRONMENT=development
# OR explicitly:
API_CORS_ORIGINS=http://localhost:3000

# Frontend (.env.local)
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1
NEXT_PUBLIC_GOOGLE_CLIENT_ID=<your-google-client-id>
```

## 8. Common Issues & Solutions

| Symptom | Likely Cause | Solution |
|---------|-------------|----------|
| HTTP 0 / NETWORK_ERROR | CORS preflight failure | Set `ENVIRONMENT=development` on backend or add `http://localhost:3000` to `CORS_ORIGINS` |
| HTTP 0 / NETWORK_ERROR | Backend not running | Start the backend: `cd backend && python -m entrypoints.api_main` |
| HTTP 0 / NETWORK_ERROR | Wrong API URL | Check `NEXT_PUBLIC_API_BASE_URL` in frontend `.env.local` |
| 401 TOKEN_INVALID | Token revoked/reused | Clear cookies and re-authenticate |
| 401 UNAUTHENTICATED | Missing/invalid credentials | Re-login |
| 422 VERIFICATION_REQUIRED | Email not verified | Complete email verification |
| 503 UNAVAILABLE | Dependencies not initialized | Check backend logs for DI wiring errors |
| 503 on /auth/google | Google OAuth not configured | Set `GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET` on backend |

## 9. Diagnostic Tools

### Frontend console logging
After the fix, network errors now log diagnostic information to the browser console:
```
[Auth:GoogleLogin] {
  idTokenPreview: "eyJhbGciOiJSUzI1...",
  error: ApiError { code: "NETWORK_ERROR", status: 0, message: "..." },
  apiBaseUrl: "http://localhost:8000/api/v1",
  display: { title: "فشل الاتصال بالخادم", message: "..." }
}
```

### Backend health endpoints
```
GET /health          → liveness probe
GET /health/ready    → readiness probe (DB + Redis + queue)
GET /health/deep     → deep health (per-component latency + disk)
```

### CORS verification
Check backend startup logs for:
```
[API] CORS allowed origins: ['http://localhost:3000']
[API] Environment: development | Frontend URL hint: (not set)
```

If you see `No CORS origins configured`, the frontend will fail to connect.
