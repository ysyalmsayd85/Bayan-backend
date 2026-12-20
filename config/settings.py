"""Single source of truth for all environment-driven config."""

# ============================================================
#  config/settings.py — Bayan Library
#  Single source of truth for all environment-driven config.
#  Uses pydantic-settings v2; reads from environment variables
#  and an optional .env file at the project root.
#
#  STAGE 2 CHANGE
#  ──────────────
#  Added two optional fields (ADMIN_USERNAME, ADMIN_FULL_NAME) so that
#  the bootstrap seeder can populate the `admins` table row with
#  human-readable metadata.  Both fields are nullable; the system works
#  fine without them.
#
#  PHASE 1 (Web Super-Admin Bootstrap)
#  ────────────────────────────────
#  Added SUPER_ADMIN_EMAILS (comma-separated list of email addresses that are
#  automatically elevated to super_admin upon email verification).  The raw
#  env var is stored as SUPER_ADMIN_EMAILS_RAW and parsed into a normalised
#  list via the SUPER_ADMIN_EMAILS property.
#
#  BAYAN MIGRATION (Centralized Core — Step 1)
#  ───────────────────────────────────────────
#  Added a "Cloudflare R2 Object Storage" block so the storage layer can
#  decouple from Telegram and persist universal HTTPS URLs in the DB.
#  All R2 fields are optional-with-defaults so existing Telegram-only
#  deployments keep booting; they become *required* only when
#  STORAGE_BACKEND is set to "r2" (enforced by a model validator).
# ============================================================

from __future__ import annotations

import json
import os
from functools import lru_cache
from typing import Annotated
from urllib.parse import urlparse

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _normalize_trusted_host(value: str) -> str:
    """Reduce a configured host entry to a bare hostname.

    Operators frequently paste the full API URL (``https://api.example.com/``)
    or include a port.  TrustedHostMiddleware compares against the bare ``Host``
    header, so a scheme/port/path never matches and *every* request is rejected
    with 400.  Stripping down to the hostname makes both forms work.
    """
    raw = value.strip()
    if not raw or raw == "*":
        return raw
    parsed = urlparse(raw if "//" in raw else f"//{raw}")
    return parsed.hostname or raw


class Settings(BaseSettings):
    """Application settings resolved from environment variables.

    All fields are read-only after construction; call get_settings()
    to obtain the process-wide singleton.
    """

    model_config = SettingsConfigDict(
        # BAYAN_ENV_FILE="" (set by tests/conftest.py) makes the suite hermetic:
        # pydantic then ignores the developer's local .env so default-assumption
        # tests see CI parity. Dev/prod leave it unset → ".env" as before.
        env_file=os.getenv("BAYAN_ENV_FILE", ".env") or None,
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # ── Telegram ─────────────────────────────────────────────
    # F-17: BOT_TOKEN is optional so the API can boot without a Telegram
    # token. Only the bot process (entrypoints/bot_main.py) requires it.
    BOT_TOKEN: str | None = Field(
        default=None,
        description="Telegram Bot API token issued by @BotFather (required only for the bot process).",
    )
    ADMIN_ID: int = Field(
        ...,
        description="Telegram user-id (integer) of the primary bot administrator.",
    )
    # ── Web Push (Stage 5.4) ───────────────────────────────
    # VAPID keys for browser push notifications (pywebpush).  All three are
    # optional: when VAPID_PRIVATE_KEY or VAPID_SUBJECT are unset the push
    # sender becomes a no-op and the API keeps booting without push delivery.
    VAPID_PUBLIC_KEY: str | None = Field(
        default=None,
        description="VAPID public key (base64url) served to browsers for PushManager subscription.",
    )
    VAPID_PRIVATE_KEY: str | None = Field(
        default=None,
        description="VAPID private key (base64url) used by pywebpush to sign push requests.",
    )
    VAPID_SUBJECT: str | None = Field(
        default=None,
        description="VAPID contact (mailto: URL) advertised to the push service.",
    )
    # ── STAGE 2: Optional admin display metadata ─────────────
    ADMIN_USERNAME: str | None = Field(
        default=None,
        description=(
            "Optional Telegram @username (no leading '@') of the primary "
            "admin.  Cached in the `admins.username` column for display in "
            "the dashboard.  Safe to omit."
        ),
    )
    ADMIN_FULL_NAME: str | None = Field(
        default=None,
        description=(
            "Optional display name of the primary admin.  Cached in the `admins.full_name` column.  Safe to omit."
        ),
    )

    # ── Persistence ──────────────────────────────────────────
    DATABASE_URL: str = Field(
        ...,
        description="SQLAlchemy-compatible async database DSN, e.g. sqlite+aiosqlite:///./bayan.db",
    )
    DATABASE_READ_URL: str | None = Field(
        default=None,
        description=(
            "Optional read-replica database DSN.  When set, read-only "
            "queries are routed to this engine.  Falls back to DATABASE_URL "
            "when not configured."
        ),
    )
    # M-10: connection-pool sizing is now config-driven. Operators can tune
    # steady-state connections per worker without a code edit.
    DB_POOL_MIN: int | None = Field(
        default=None,
        description=("Steady-state SQLAlchemy async connection pool size per worker. Falls back to 5 when unset."),
    )
    DB_POOL_MAX: int | None = Field(
        default=None,
        description=("SQLAlchemy async connection pool max_overflow (burst) per worker. Falls back to 5 when unset."),
    )
    REDIS_URL: str = Field(
        default="redis://localhost:6379/0",
        description="Redis connection URL used for caching and conversation state.",
    )

    # ── Multi-tenant schema scoping (P1-4) ──────────────────
    # Schema-per-tenant DB isolation is enforced as a fail-closed backstop on
    # top of the logical `tenant_id` column filtering.  The allowlist below is
    # config-driven (no code edits needed to admit a new tenant schema);
    # requests whose resolved tenant schema is NOT in this list are denied
    # (default-deny) at both the request boundary and the DB access layer.
    TENANT_SCHEMA_ALLOWLIST: list[str] = Field(
        default=["public", "tenant_default"],
        description=(
            "Postgres schemas considered valid tenant scopes.  A request whose "
            "tenant resolves to a schema outside this list is rejected (default "
            "deny).  Driven by config so new tenants can be admitted without "
            "code edits.  `public` is the default/legacy schema (all tenant_id-"
            "filtered tables live there today)."
        ),
    )
    TENANT_SCHEMA_PREFIX: str = Field(
        default="tenant_",
        description=(
            "Prefix used to build a tenant's Postgres schema name from its slug, "
            "e.g. `tenant_acme-corp` for slug `acme-corp` (see "
            "infrastructure/database/tenant_schema.py)."
        ),
    )
    TENANT_DEFAULT_SCHEMA: str = Field(
        default="public",
        description=(
            "Schema used when no tenant is explicitly scoped (the default/legacy "
            "tenant).  Must be a member of TENANT_SCHEMA_ALLOWLIST.  The default "
            "tenant must resolve here — NOT to a per-tenant schema — because all "
            "existing physical tables live in `public`."
        ),
    )

    # ── Rate Limiting ────────────────────────────────────────
    TRUSTED_PROXY_COUNT: int = Field(
        default=0,
        description=(
            "Number of trusted reverse-proxy hops.  When > 0, the rightmost "
            "N entries in X-Forwarded-For are trusted; the first untrusted "
            "hop is used as the client IP.  Set to 0 (default) to use "
            "request.client.host directly (no proxy).  Set to 1 when behind "
            "a single reverse proxy (e.g. Nginx, Cloudflare)."
        ),
    )

    # ── External AI ──────────────────────────────────────────
    GROQ_API_KEY: str = Field(
        default="",
        description=(
            "API key for the Groq inference service.  When empty (default) "
            "and GEMINI_API_KEY is also absent, AI features are disabled "
            "with a boot-time warning.  Set B_AI_REQUIRED=true to fail "
            "hard instead."
        ),
    )
    GEMINI_API_KEY: str = Field(
        default="",
        description=(
            "API key for the Google Gemini inference service (cross-provider "
            "fallback).  When empty and GROQ_API_KEY is also absent, AI "
            "features are disabled with a boot-time warning."
        ),
    )
    B_AI_REQUIRED: bool = Field(
        default=False,
        description=(
            "When true, the system MUST boot with at least one functional "
            "LLM provider.  If no key is set, boot fails with a clear "
            "error.  Default false (graceful degradation)."
        ),
    )
    LLM_PRIMARY_MODEL: str = Field(
        default="openai/gpt-oss-120b",
        description=(
            "Groq model ID used as the primary LLM.  The deprecated "
            "llama-3.3-70b-versatile was announced for removal on "
            "2026-06-17; openai/gpt-oss-120b is the current recommended "
            "production replacement as of 2026-06-23."
        ),
    )
    LLM_FALLBACK_MODEL: str = Field(
        default="openai/gpt-oss-20b",
        description=(
            "Secondary Groq model ID used when the primary Groq model is "
            "unavailable.  This is also a Groq path — do NOT feed it to "
            "GeminiAdapter.  See GEMINI_FALLBACK_MODEL for the cross-provider "
            "fallback that is used when the entire Groq service is down."
        ),
    )
    GEMINI_FALLBACK_MODEL: str = Field(
        default="gemini-2.0-flash-lite",
        description="Google Gemini model ID used when Groq is unavailable (cross-provider fallback).",
    )

    # ── Bulk upload limits (Phase 1: Ingestion Pipeline) ─────
    BULK_UPLOAD_MAX_FILES: int = Field(
        default=500,
        description="Maximum number of files per bulk upload-urls request.",
    )
    BULK_UPLOAD_MAX_SIZE_MB: int = Field(
        default=200,
        description="Maximum file size in MB per uploaded book.",
    )
    ARCHIVE_MAX_SIZE_GB: int = Field(
        default=4,
        description="Maximum archive file size in GB per uploaded archive.",
    )
    ARCHIVE_MAX_UNCOMPRESSED_GB: int = Field(
        default=8,
        description="Maximum total uncompressed size in GB for archive extraction.",
    )
    ARCHIVE_MAX_ENTRIES: int = Field(
        default=1000,
        description="Maximum number of entries allowed in a single archive.",
    )
    ARCHIVE_MAX_COMPRESSION_RATIO: int = Field(
        default=100,
        description="Maximum compression ratio (uncompressed/compressed) per entry — zip-bomb protection.",
    )

    # ── Delivery mode (P3-10 single-writer discipline) ──────
    DELIVERY_MODE: str = Field(
        default="stream",
        description=(
            "Controls which delivery consumer(s) the bot starts.  "
            '"stream" — Redis Stream consumer only (default, low-latency).  '
            '"outbox" — Postgres outbox consumer only (legacy, simple).  '
            '"dual" — both consumers (backward-compat, may deliver twice).  '
            "Only ONE writer should be active in production to avoid duplicates."
        ),
    )

    # ── Book Import / Harvest subsystem (independent service) ─
    BOOK_IMPORT_ENABLED: bool = Field(
        default=True,
        description=(
            "Master switch for the Book Import / Harvest subsystem. "
            "When false, the import worker does not start and import-only "
            "dependencies (scrapers/discovery/harvest wiring) are not loaded "
            "by the import process. Core API/Bot/DB/Redis remain operational."
        ),
    )
    BOOK_IMPORT_EMBED_IN_CORE_WORKER: bool = Field(
        default=False,
        description=(
            "When true, worker_main also runs harvest/discovery loops (legacy mode). "
            "Default false: use the dedicated book-import worker process for isolation."
        ),
    )
    BOOK_IMPORT_WORKER_HEALTH_PORT: int = Field(
        default=9091,
        description="Health server port for the independent book-import worker.",
    )
    BOOK_IMPORT_WORKER_HEALTH_HOST: str = Field(
        default="0.0.0.0",
        description="Health server host for the independent book-import worker.",
    )
    BOOK_IMPORT_SHUTDOWN_TIMEOUT_SECONDS: float = Field(
        default=30.0,
        description="Max seconds to wait for in-flight import jobs during graceful shutdown.",
    )
    BOOK_IMPORT_MAX_RETRIES: int = Field(
        default=3,
        description="Maximum retry attempts per import queue item before terminal failure.",
    )
    BOOK_IMPORT_RETRY_BACKOFF_SECONDS: float = Field(
        default=5.0,
        description="Base seconds for exponential backoff between import retries.",
    )
    BOOK_IMPORT_RETRY_BACKOFF_MAX_SECONDS: float = Field(
        default=120.0,
        description="Maximum seconds for exponential backoff between import retries.",
    )
    BOOK_IMPORT_SOURCE_FAILURE_THRESHOLD: int = Field(
        default=5,
        description="Consecutive failures before a source circuit breaker opens.",
    )
    BOOK_IMPORT_SOURCE_RECOVERY_SECONDS: float = Field(
        default=300.0,
        description="Seconds an open source circuit breaker stays open before half-open probe.",
    )
    BOOK_IMPORT_OPERATION_TIMEOUT_SECONDS: float = Field(
        default=60.0,
        description="Default timeout for a single import source operation.",
    )

    # ── Environment ─────────────────────────────────────────
    ENVIRONMENT: str = Field(
        default="development",
        description=(
            'Runtime environment: "development" or "production".  '
            "Used to enable dev-only defaults (e.g. CORS localhost)."
        ),
    )

    # ── CORS (S6 hardening) ──────────────────────────────────
    # ``NoDecode`` hands the raw string to the before-validator so the
    # documented comma-separated form (``CORS_ORIGINS=a.com,b.com``) is
    # accepted — pydantic-settings would otherwise JSON-decode the value and
    # crash startup.  Both ``CORS_ORIGINS`` and the legacy ``API_CORS_ORIGINS`
    # are honoured: the app's own startup warning tells operators to set
    # ``CORS_ORIGINS``, but the field previously only read the legacy alias,
    # so following the warning silently produced an empty allowlist and every
    # browser preflight (login, refresh) failed with CORS 400.
    CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        description=(
            "Comma-separated list of allowed CORS origins.  "
            "An empty list (default) denies all cross-origin requests.  "
            'Set to "*" to allow all origins (insecure — dev only).  '
            "The legacy API_CORS_ORIGINS name is still honoured."
        ),
        validation_alias=AliasChoices("CORS_ORIGINS", "API_CORS_ORIGINS"),
    )

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def cors_origins_parse(cls, v: object) -> object:
        if isinstance(v, str):
            raw = v.strip()
            if raw.startswith("["):
                return json.loads(raw)
            return [origin.strip() for origin in raw.split(",") if origin.strip()]
        return v

    @field_validator("CORS_ORIGINS")
    @classmethod
    def cors_origins_valid(cls, v: list[str]) -> list[str]:
        cleaned = [o.strip().rstrip("/") for o in v if o.strip()]
        if not cleaned:
            return cleaned
        if cleaned == ["*"]:
            return cleaned
        for origin in cleaned:
            if not origin.startswith(("https://", "http://")):
                raise ValueError(
                    f'CORS origin {origin!r} must be "*" or an absolute URL '
                    "starting with https:// (or http:// for local dev)."
                )
        return cleaned

    # ── Frontend URL (optional) ──────────────────────────────
    RAILWAY_FRONTEND_URL: str | None = Field(
        default=None,
        description=(
            "Your Railway frontend domain (e.g. https://bayan-frontend-xxx.up.railway.app). "
            "When set, this origin is automatically added to CORS allowed origins in production."
        ),
    )
    FRONTEND_URL: str | None = Field(
        default=None,
        description=(
            "Canonical frontend origin (e.g. https://bayan-frontend-od5v.vercel.app). "
            "Added to CORS allowed origins when CORS_ORIGINS is not explicitly set."
        ),
    )

    @property
    def cors_origins(self) -> list[str]:
        """Return effective CORS origins.

        Priority (first non-empty wins):
          1. Explicit CORS_ORIGINS env var
          2. FRONTEND_URL / RAILWAY_FRONTEND_URL + dev fallbacks
          3. Development: localhost:3000 + 127.0.0.1:3000
          4. Production: denied (empty list)
        """
        if self.CORS_ORIGINS:
            return self.CORS_ORIGINS
        origins: list[str] = []
        for candidate in (self.FRONTEND_URL, self.RAILWAY_FRONTEND_URL):
            if candidate:
                # A trailing slash (or path) would never byte-match the browser's
                # ``Origin`` header, silently breaking CORS — normalise it away.
                normalized = candidate.strip().rstrip("/")
                if normalized and normalized not in origins:
                    origins.append(normalized)
        if self.ENVIRONMENT == "development":
            origins.extend(["http://localhost:3000", "http://127.0.0.1:3000"])
        return origins

    # ── Trusted Hosts (R9) ───────────────────────────────────
    # ``NoDecode`` mirrors ``CORS_ORIGINS``: the documented comma-separated
    # form (``TRUSTED_HOSTS=api.example.com,*.example.com``) must be accepted,
    # otherwise pydantic-settings JSON-decodes the value and crashes startup
    # with a SettingsError — taking the whole API down in a restart loop.
    TRUSTED_HOSTS: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        description=(
            "Comma-separated list of allowed HTTP ``Host`` header values backed "
            "by TrustedHostMiddleware. Values are bare hostnames (no scheme or "
            "port); a leading ``*.`` matches subdomains (e.g. ``*.railway.app``). "
            "Empty (default) means they are derived from the environment: in "
            "development/test any of localhost/127.0.0.1/[::1]/testserver are "
            "accepted; in production the RAILWAY_FRONTEND_URL hostname plus "
            "``*.railway.app`` are accepted. Custom API domains must be set "
            "explicitly here in production."
        ),
    )

    @field_validator("TRUSTED_HOSTS", mode="before")
    @classmethod
    def trusted_hosts_parse(cls, v: object) -> object:
        if isinstance(v, str):
            raw = v.strip()
            if not raw:
                return []
            if raw.startswith("["):
                return json.loads(raw)
            return [host.strip() for host in raw.split(",") if host.strip()]
        return v

    @property
    def trusted_hosts(self) -> list[str]:
        """Return the effective TrustedHostMiddleware allowlist (R9).

        Priority:
          1. Explicit TRUSTED_HOSTS env var (hostnames or full URLs; ``*.``
             wildcards OK) — normalised to bare hostnames.
          2. Development/test: localhost, 127.0.0.1, testserver, test,
             www.example.com (IPv6 literals are not supported)
          3. Production: the RAILWAY_FRONTEND_URL hostname + ``*.railway.app``
             so Railway-deployed frontends and the API's own *.railway.app
             origin are accepted. Custom API domains must be listed in
             TRUSTED_HOSTS.

        In production ``*.railway.app`` is appended unconditionally (even when
        TRUSTED_HOSTS is set) so the API's own host can never lock itself out.
        """
        hosts: list[str] = []
        if self.TRUSTED_HOSTS:
            hosts.extend(_normalize_trusted_host(_h) for _h in self.TRUSTED_HOSTS)
        else:
            if self.RAILWAY_FRONTEND_URL:
                try:
                    hostname = urlparse(self.RAILWAY_FRONTEND_URL).hostname
                    if hostname:
                        hosts.append(hostname)
                except ValueError:
                    pass
            if self.ENVIRONMENT != "production":
                # [::1] intentionally omitted: Starlette's TrustedHostMiddleware
                # splits the Host header on ':' so IPv6 literals cannot match.
                hosts.extend(["localhost", "127.0.0.1", "testserver", "test", "www.example.com"])
        if self.ENVIRONMENT == "production":
            # The API itself is deployed on Railway, so its own *.railway.app
            # Host must always be trusted — regardless of where the frontend is
            # hosted (Vercel, a custom domain, ...) and even when an explicit
            # TRUSTED_HOSTS is configured.  Previously this was gated on the
            # *frontend* being on Railway and skipped entirely when
            # TRUSTED_HOSTS was set, so either case dropped the API's own host
            # from the allowlist and TrustedHostMiddleware (outermost) rejected
            # every request with 400 — including browser CORS preflights,
            # surfacing as "No response from server".
            hosts.append("*.railway.app")
        seen: set[str] = set()
        unique_hosts: list[str] = []
        for host in hosts:
            if host and host not in seen:
                seen.add(host)
                unique_hosts.append(host)
        return unique_hosts

    # ── API Docs visibility (Phase 1 hardening) ──────────────
    EXPOSE_API_DOCS: bool = Field(
        default=False,
        description=(
            "When True, /docs, /redoc, and /openapi.json are served. Production deployments should keep this False."
        ),
    )

    # ── Upload validation (Phase 1 hardening) ────────────────
    MAX_UPLOAD_BYTES: int = Field(
        default=10 * 1024 * 1024,
        description=(
            "Maximum allowed file size in bytes for any user upload (avatar, book covers, etc.). Default 10 MB."
        ),
    )

    # ── Cookie security (R8) ─────────────────────────────────
    # Defaults to True when ENVIRONMENT=production and False otherwise
    # (so cookie-mode refresh works over plain http://localhost in dev).
    # Explicitly set to True/False to override regardless of environment.
    # A boot-time warning is emitted when this is False in production.
    COOKIE_SECURE: bool | None = Field(
        default=None,
        description=(
            "Set the Secure flag on the httpOnly bayan_refresh auth cookie. "
            "Defaults: True in production, False in development. Set explicitly "
            "to override; a boot-time warning is emitted when False in production."
        ),
    )
    AUTH_COOKIE_SAMESITE: str = Field(
        default="lax",
        description=(
            "SameSite policy for the bayan_refresh auth cookie. "
            "Use 'none' for cross-site frontend/backend deployments (requires Secure). "
            "Defaults to 'lax' for local/dev compatibility."
        ),
    )
    AUTH_EXPOSE_REFRESH_TOKEN_IN_BODY: bool = Field(
        default=False,
        description=(
            "When False (default), refresh_token is delivered only via httpOnly "
            "cookie and omitted from JSON auth responses. Set True only for "
            "explicit legacy non-browser clients and test this mode separately."
        ),
    )

    @field_validator("AUTH_COOKIE_SAMESITE")
    @classmethod
    def auth_cookie_samesite_valid(cls, v: str) -> str:
        value = v.strip().lower()
        if value not in {"lax", "strict", "none"}:
            raise ValueError("AUTH_COOKIE_SAMESITE must be one of: lax, strict, none.")
        return value

    @model_validator(mode="after")
    def cookie_secure_resolve(self) -> Settings:
        """Resolve COOKIE_SECURE default from ENVIRONMENT, then warn in prod."""
        if self.COOKIE_SECURE is None:
            self.COOKIE_SECURE = self.ENVIRONMENT == "production"
        if self.ENVIRONMENT == "production" and not self.COOKIE_SECURE:
            import logging

            logging.getLogger("bayan.settings").warning(
                "COOKIE_SECURE=false in production — auth cookies will NOT "
                "have the Secure flag. This is insecure and should only be "
                "used for local development."
            )
        if self.AUTH_COOKIE_SAMESITE == "none" and not self.COOKIE_SECURE:
            raise ValueError("AUTH_COOKIE_SAMESITE='none' requires COOKIE_SECURE=true.")
        return self

    # ── Security ─────────────────────────────────────────────
    ADMIN_API_KEY: str | None = Field(
        default=None,
        description=(
            "Admin API key for protected endpoints (X-Admin-Key / Bearer). "
            "When unset, admin endpoints return 503 (fail-closed). "
            "Must be ≥ 16 characters when set."
        ),
    )
    AUDIT_HMAC_KEY: str = Field(
        ...,
        description=(
            "Secret key (≥ 32 bytes recommended) used to sign audit-log "
            "HMAC digests.  Never share or commit this value."
        ),
    )
    # ── JWT (M-17/M-18 remediation) ───────────────────────────
    # Historically JWT_SECRET_KEY lived only in AuthSettings; the main
    # Settings model silently ignored it (extra="ignore"), so a misconfigured
    # deployment could boot without any signing secret.  We now surface it
    # here so boot fails fast with a clear error when it is missing or weak.
    JWT_SECRET_KEY: str = Field(
        ...,
        description=(
            "HMAC secret key for signing JWT tokens.  REQUIRED — must be at "
            "least 32 bytes.  Never share or commit this value."
        ),
    )

    # ── Cloudflare R2 Object Storage (Bayan migration) ───────
    # These fields back the R2StorageAdapter (Step 2).  They are optional
    # so the codebase still boots in "local" mode; the model validator
    # below promotes them to required when STORAGE_BACKEND == "r2".
    STORAGE_BACKEND: str = Field(
        default="local",
        description=(
            "Active FileStoragePort implementation: 'local' (LocalStorageAdapter, "
            "dev/single-host) or 'r2' (R2StorageAdapter, production object store)."
        ),
    )
    R2_ACCOUNT_ID: str | None = Field(
        default=None,
        description=(
            "Cloudflare account id.  Used to derive the S3-compatible endpoint "
            "https://<account_id>.r2.cloudflarestorage.com when R2_ENDPOINT_URL "
            "is not set explicitly."
        ),
    )
    R2_ACCESS_KEY_ID: str | None = Field(
        default=None,
        description="R2 access key id (S3-compatible credential).",
    )
    R2_SECRET_ACCESS_KEY: str | None = Field(
        default=None,
        description="R2 secret access key (S3-compatible credential). Never commit.",
    )
    R2_BUCKET: str | None = Field(
        default=None,
        description="R2 bucket name where book objects are stored.",
    )
    R2_ENDPOINT_URL: str | None = Field(
        default=None,
        description=(
            "Optional explicit S3 endpoint override.  When unset it is derived "
            "from R2_ACCOUNT_ID.  Useful for MinIO/local S3 emulation in tests."
        ),
    )
    R2_PUBLIC_BASE_URL: str | None = Field(
        default=None,
        description=(
            "Public HTTPS base URL for stored objects (R2 public bucket domain "
            "or a Cloudflare custom/CDN domain), e.g. https://files.bayan.app. "
            "save_file() concatenates this with the object key to produce the "
            "universal URL persisted in Book.file_url.  Required for public mode."
        ),
    )
    R2_PRESIGN_EXPIRY: int = Field(
        default=3600,
        description=(
            "Seconds a presigned URL remains valid.  Only consulted when the "
            "adapter is configured to issue presigned (private-bucket) URLs."
        ),
    )

    # ── Entitled, expiring downloads (P1-3) ──────────────────
    DOWNLOAD_TOKEN_SECRET: str = Field(
        default="",
        description=(
            "HMAC signing secret for short-lived per-user download tokens.  Must "
            "be at least 32 bytes.  If empty, falls back to JWT_SECRET_KEY at boot."
        ),
    )
    DOWNLOAD_TOKEN_TTL_SECONDS: int = Field(
        default=300,
        description=(
            "Seconds an issued download token remains valid (short-lived by "
            "design — satisfies the 'expiring download' requirement)."
        ),
    )
    DOWNLOAD_LIMIT_PER_WINDOW: int = Field(
        default=20,
        description=(
            "Max entitled downloads a single user may perform within "
            "DOWNLOAD_LIMIT_WINDOW_SECONDS.  Enforced by the storage proxy."
        ),
    )
    DOWNLOAD_LIMIT_WINDOW_SECONDS: int = Field(
        default=86400,
        description="Sliding/rolling window length for the per-user download limit.",
    )

    # ── Elasticsearch (SearchPort) ──────────────────────────
    ELASTICSEARCH_HOSTS: list[str] = Field(
        default=[],
        description=(
            "Comma-separated list of Elasticsearch node URLs, e.g. "
            '"http://localhost:9200,http://es2:9200".  When empty the '
            "SearchPort falls back to PostgreSQL FTS."
        ),
    )
    ELASTICSEARCH_INDEX: str = Field(
        default="books",
        description="Elasticsearch index name for book search.",
    )

    # ── Queue settings (QueuePort) ──────────────────────────
    QUEUE_HARVEST_STREAM_KEY: str = Field(
        default="harvest:queue",
        description="Redis stream key for the harvest job queue.",
    )

    # ── Web super-admin emails ──────────────────────────────
    SUPER_ADMIN_EMAILS_RAW: str | None = Field(
        default=None,
        description=(
            "Comma-separated list of email addresses that are automatically "
            "elevated to super_admin upon email verification.  Case-insensitive, "
            'whitespace-tolerant.  E.g. "owner@example.com,cofounder@example.com".  '
            "Removing an address does NOT demote an existing admin (manual only)."
        ),
        validation_alias="SUPER_ADMIN_EMAILS",
    )

    @property
    def SUPER_ADMIN_EMAILS(self) -> list[str]:
        """Parse SUPER_ADMIN_EMAILS_RAW into a normalised list."""
        raw = self.SUPER_ADMIN_EMAILS_RAW
        if not raw:
            return []
        parts = raw.split(",")
        return [e.strip().lower() for e in parts if e.strip()]

    # ── Optional / Operational ───────────────────────────────
    SENTRY_DSN: str | None = Field(
        default=None,
        description=(
            "Sentry DSN for error tracking.  When set, errors in the API, "
            "worker, and bot are automatically reported to Sentry.  Leave "
            "unset to disable."
        ),
    )
    SENTRY_ENVIRONMENT: str | None = Field(
        default=None,
        description=(
            'Sentry environment tag (e.g. production, staging, development). Falls back to "development" when not set.'
        ),
    )

    PROXIES: str | None = Field(
        default=None,
        description=(
            "Optional HTTP/SOCKS proxy URL forwarded to the Telegram client, "
            "e.g. socks5://user:pass@host:1080.  Leave unset to disable."
        ),
    )
    ENABLE_TRACEMALLOC: bool = Field(
        default=False,
        description=(
            "When True, tracemalloc is started at process boot to aid memory "
            "profiling.  Should remain False in production unless debugging."
        ),
    )

    # ── Validators ───────────────────────────────────────────

    @field_validator("BOT_TOKEN")
    @classmethod
    def bot_token_not_empty(cls, v: str | None) -> str | None:
        """Strip; an empty value resolves to None so API-only boot works (F-17)."""
        if v is None:
            return None
        v = v.strip()
        if not v:
            return None
        return v

    @field_validator("ADMIN_ID")
    @classmethod
    def admin_id_positive(cls, v: int) -> int:
        """Validate ADMIN_ID is a positive integer."""
        if v <= 0:
            raise ValueError(f"ADMIN_ID must be a positive integer, got {v}.")
        return v

    @field_validator("ADMIN_USERNAME")
    @classmethod
    def admin_username_no_at(cls, v: str | None) -> str | None:
        """Strip a leading '@' so the env value can be either form."""
        if v is None:
            return None
        v = v.strip().lstrip("@")
        return v or None

    @field_validator("AUDIT_HMAC_KEY")
    @classmethod
    def hmac_key_strength(cls, v: str) -> str:
        """Validate the HMAC key is at least 32 bytes."""
        if len(v.encode()) < 32:
            raise ValueError("AUDIT_HMAC_KEY should be at least 32 bytes for adequate HMAC security.")
        return v

    @field_validator("JWT_SECRET_KEY")
    @classmethod
    def jwt_secret_key_strength(cls, v: str) -> str:
        """Validate the JWT signing secret is at least 32 bytes."""
        v = v.strip()
        if not v:
            raise ValueError("JWT_SECRET_KEY is required and must not be empty.")
        if len(v.encode()) < 32:
            raise ValueError("JWT_SECRET_KEY should be at least 32 bytes for adequate HMAC security.")
        return v

    # ── Bayan migration: storage validators ──────────────────

    @field_validator("DELIVERY_MODE")
    @classmethod
    def delivery_mode_supported(cls, v: str) -> str:
        """Validate DELIVERY_MODE is one of the supported values."""
        v = v.strip().lower()
        if v not in {"stream", "outbox", "dual"}:
            raise ValueError(f"DELIVERY_MODE must be 'stream', 'outbox', or 'dual', got {v!r}.")
        return v

    @field_validator("STORAGE_BACKEND")
    @classmethod
    def storage_backend_supported(cls, v: str) -> str:
        """Validate STORAGE_BACKEND is 'local' or 'r2'."""
        v = v.strip().lower()
        if v not in {"local", "r2"}:
            raise ValueError(f"STORAGE_BACKEND must be 'local' or 'r2', got {v!r}.")
        return v

    @field_validator("R2_PUBLIC_BASE_URL")
    @classmethod
    def r2_public_base_url_clean(cls, v: str | None) -> str | None:
        """Normalise the public base URL: require https/http and drop trailing '/'."""
        if v is None:
            return None
        v = v.strip().rstrip("/")
        if not v:
            return None
        if not v.startswith(("https://", "http://")):
            raise ValueError("R2_PUBLIC_BASE_URL must be an absolute URL starting with https:// (or http://).")
        return v

    @property
    def effective_r2_endpoint(self) -> str | None:
        """Resolve the S3-compatible endpoint for the R2 client.

        Prefers the explicit R2_ENDPOINT_URL; otherwise derives the standard
        Cloudflare endpoint from R2_ACCOUNT_ID.  Returns None when neither is
        configured (only valid in 'local' mode).
        """
        if self.R2_ENDPOINT_URL:
            return self.R2_ENDPOINT_URL.strip().rstrip("/")
        if self.R2_ACCOUNT_ID:
            return f"https://{self.R2_ACCOUNT_ID.strip()}.r2.cloudflarestorage.com"
        return None

    @model_validator(mode="after")
    def r2_config_complete_when_active(self) -> Settings:
        """Guard: require R2 credentials when STORAGE_BACKEND is 'r2'.

        Fails fast at boot rather than at the first upload.
        """
        if self.STORAGE_BACKEND != "r2":
            return self

        missing: list[str] = []
        if not self.R2_ACCESS_KEY_ID:
            missing.append("R2_ACCESS_KEY_ID")
        if not self.R2_SECRET_ACCESS_KEY:
            missing.append("R2_SECRET_ACCESS_KEY")
        if not self.R2_BUCKET:
            missing.append("R2_BUCKET")
        if not self.R2_PUBLIC_BASE_URL:
            missing.append("R2_PUBLIC_BASE_URL")
        if not self.effective_r2_endpoint:
            missing.append("R2_ACCOUNT_ID or R2_ENDPOINT_URL")

        if missing:
            raise ValueError("STORAGE_BACKEND='r2' requires the following settings: " + ", ".join(missing))
        return self

    @model_validator(mode="after")
    def tenant_schema_config_sane(self) -> Settings:
        """Guard: tenant schema allowlist is coherent and default-deny safe.

        Ensures the default schema is a member of the allowlist and that the
        allowlist names are non-empty and contain no SQL-hazardous characters
        (they are interpolated into raw ``SET search_path`` statements).
        """
        allowed = set(self.TENANT_SCHEMA_ALLOWLIST)
        if not allowed:
            raise ValueError("TENANT_SCHEMA_ALLOWLIST must not be empty.")
        if self.TENANT_DEFAULT_SCHEMA not in allowed:
            raise ValueError(
                f"TENANT_DEFAULT_SCHEMA={self.TENANT_DEFAULT_SCHEMA!r} must be a "
                f"member of TENANT_SCHEMA_ALLOWLIST={sorted(allowed)!r}."
            )
        for schema in allowed:
            if not schema or not schema.replace("_", "").isalnum():
                raise ValueError(
                    f"Invalid schema name in TENANT_SCHEMA_ALLOWLIST: {schema!r}. "
                    "Only letters, digits and underscores are allowed."
                )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide Settings singleton.

    The result is cached after the first call so that .env is parsed only
    once.  Call ``get_settings.cache_clear()`` in tests to reload.
    """
    # pydantic-settings resolves all required fields from environment variables
    # and the .env file at runtime — not from constructor arguments.
    # pyright cannot infer this statically, so the call-arg error is a
    # known false positive for pydantic-settings v2; the ignore is intentional.
    return Settings()  # type: ignore[call-arg]
