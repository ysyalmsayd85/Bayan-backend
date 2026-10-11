"""HTTP router for API key management endpoints.

SAAS TRANSFORMATION — Phase 3, S14

GET    /api-keys          — list keys for current tenant
POST   /api-keys          — create a new API key (plaintext returned once)
DELETE /api-keys/{key_id} — revoke an API key
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends

from application.use_cases.api_keys.create_api_key_uc import (
    CreateApiKeyInput,
    CreateApiKeyUseCase,
)
from application.use_cases.api_keys.list_api_keys_uc import ListApiKeysUseCase
from application.use_cases.api_keys.revoke_api_key_uc import (
    RevokeApiKeyInput,
    RevokeApiKeyUseCase,
)
from domain.value_objects.api_key_scope import ApiKeyScope
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import (
    get_create_api_key_use_case,
    get_list_api_keys_use_case,
    get_revoke_api_key_use_case,
    http_error,
)
from presentation.api.schemas.api_key_schema import (
    ApiKeyListResponse,
    ApiKeyOut,
    CreateApiKeyRequest,
    CreateApiKeyResponse,
    RevokeApiKeyResponse,
)
from shared.errors import AppError
from shared.ids import UserId

logger = logging.getLogger("bayan.api.api_keys")

router = APIRouter(prefix="/api-keys", tags=["api-keys"])


@router.get("")
async def list_api_keys(
    current_user: UserId = Depends(get_current_user),
    list_uc: ListApiKeysUseCase = Depends(get_list_api_keys_use_case),
) -> ApiKeyListResponse:
    result = await list_uc()
    if result.is_err():
        raise http_error(result.error)
    output = result.unwrap()
    return ApiKeyListResponse(
        keys=[
            ApiKeyOut(
                id=k.id,
                name=k.name,
                key_prefix=k.key_prefix,
                scopes=[s.value for s in k.scopes],
                is_active=k.is_active,
                created_at=k.created_at,
                last_used_at=k.last_used_at,
            )
            for k in output.keys
        ],
    )


@router.post("", status_code=201)
async def create_api_key(
    body: CreateApiKeyRequest,
    current_user: UserId = Depends(get_current_user),
    create_uc: CreateApiKeyUseCase = Depends(get_create_api_key_use_case),
) -> CreateApiKeyResponse:
    scopes = []
    for s in body.scopes:
        try:
            scopes.append(ApiKeyScope(s))
        except ValueError:
            raise http_error(AppError.INVALID_INPUT)

    result = await create_uc(
        CreateApiKeyInput(
            name=body.name,
            scopes=scopes,
            user_id=current_user,
        )
    )
    if result.is_err():
        raise http_error(result.error)
    output = result.unwrap()
    return CreateApiKeyResponse(
        key_id=output.key_id,
        plaintext_key=output.plaintext_key,
        key_prefix=output.key_prefix,
        name=output.name,
        scopes=frozenset(s.value for s in output.scopes),
    )


@router.delete("/{key_id}")
async def revoke_api_key(
    key_id: str,
    current_user: UserId = Depends(get_current_user),
    revoke_uc: RevokeApiKeyUseCase = Depends(get_revoke_api_key_use_case),
) -> RevokeApiKeyResponse:
    result = await revoke_uc(RevokeApiKeyInput(key_id=key_id))
    if result.is_err():
        raise http_error(result.error)
    output = result.unwrap()
    return RevokeApiKeyResponse(key_id=output.key_id, was_revoked=output.was_revoked)
