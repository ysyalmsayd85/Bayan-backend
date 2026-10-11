"""Pydantic request/response schemas for API key management.

SAAS TRANSFORMATION — Phase 3, S14
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class CreateApiKeyRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255, description="Human-readable label for the key")
    scopes: list[str] = Field(..., description="List of permission scopes (e.g. ['books:read', 'search'])")


class CreateApiKeyResponse(BaseModel):
    key_id: str
    plaintext_key: str
    key_prefix: str
    name: str
    scopes: frozenset[str]


class ApiKeyOut(BaseModel):
    id: str
    name: str
    key_prefix: str
    scopes: list[str]
    is_active: bool
    created_at: datetime
    last_used_at: datetime | None = None


class ApiKeyListResponse(BaseModel):
    keys: list[ApiKeyOut]


class RevokeApiKeyResponse(BaseModel):
    key_id: str
    was_revoked: bool
