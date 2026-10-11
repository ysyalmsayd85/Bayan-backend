"""Shared helpers for one-time codes (F-001 / 5.6.4)."""

from __future__ import annotations

import hashlib


def hash_otp_code(code: str) -> str:
    """Return a SHA-256 digest of an OTP code.

    One-time codes must never appear raw in cache keys or stored values:
    hashing removes the plaintext-timing oracle described in the deep audit
    (§5) while keeping verification exact-match.
    """
    return hashlib.sha256(code.encode("utf-8")).hexdigest()
