"""config/branding.py — Single source of truth for Bayan brand identity.

Every presentation layer (Telegram, API, Web, Mobile) and every infra log
reads its identity from this module.  Change one file to rebrand the entire
system.
"""

from __future__ import annotations

# ── Application identity ──────────────────────────────────────────────────────
APP_NAME: str = "Bayan Library"
"""Human-readable product name displayed in UIs and messages."""

CORE_NAME: str = "Bayan Core System"
"""Internal platform name used in logs, metrics, and diagnostics."""

APP_SLUG: str = "bayan"
"""Short URL-safe identifier for cache key prefixes, routing, and env vars."""

VERSION: str = "1.0.0"
"""Semantic version of the application."""

# ── User-agent ────────────────────────────────────────────────────────────────
USER_AGENT: str = f"{APP_SLUG}/1.0 (+https://t.me/bayan_library)"
"""Default user-agent sent to external HTTP services (APIs, scrapers)."""

# ── Database identifiers ──────────────────────────────────────────────────────
DB_APPLICATION_NAME: str = f"{APP_SLUG}_core"
"""Value sent to PostgreSQL via ``application_name`` for connection tracking."""

# ── Cache key prefix ──────────────────────────────────────────────────────────
CACHE_KEY_PREFIX: str = f"{APP_SLUG}:"
"""Prefix for all Redis cache keys to avoid collisions in shared instances."""
