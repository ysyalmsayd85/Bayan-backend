from __future__ import annotations

import logging

from fastapi import APIRouter, Depends

from application.use_cases.notifications.delete_notification_uc import (
    DeleteNotificationInput,
    DeleteNotificationUseCase,
)
from application.use_cases.notifications.get_preferences_uc import (
    GetNotificationPreferencesInput,
    GetNotificationPreferencesUseCase,
)
from application.use_cases.notifications.list_notifications_uc import (
    ListNotificationsInput,
    ListNotificationsUseCase,
)
from application.use_cases.notifications.mark_all_notifications_read_uc import (
    MarkAllNotificationsReadInput,
    MarkAllNotificationsReadUseCase,
)
from application.use_cases.notifications.mark_notification_read_uc import (
    MarkNotificationReadInput,
    MarkNotificationReadUseCase,
)
from application.use_cases.notifications.update_preferences_uc import (
    UpdateNotificationPreferenceUseCase,
    UpdatePreferenceInput,
)
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import (
    get_delete_notification_uc,
    get_list_notifications_uc,
    get_mark_all_notifications_read_uc,
    get_mark_notification_read_uc,
    get_notification_prefs_uc,
    get_update_notification_prefs_uc,
    http_error,
)
from presentation.api.schemas.notification_schema import (
    NotificationListOut,
    NotificationOut,
    NotificationPreferenceOut,
    NotificationPreferencesOut,
    UpdateNotificationPreferenceIn,
)
from shared.ids import UserId
from shared.pagination import clamp_limit, clamp_offset

logger = logging.getLogger("bayan.api.notifications")

router = APIRouter(prefix="/users/me/notifications", tags=["notifications"])


@router.get("", response_model=NotificationListOut)
async def list_notifications(
    limit: int = 50,
    offset: int = 0,
    current_user: UserId = Depends(get_current_user),
    uc: ListNotificationsUseCase = Depends(get_list_notifications_uc),
) -> NotificationListOut:
    result = await uc(
        ListNotificationsInput(
            user_id=current_user,
            limit=clamp_limit(limit),
            offset=clamp_offset(offset),
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return NotificationListOut(
        notifications=[
            NotificationOut(
                id=n.id,
                type=n.type,
                title=n.title,
                body=n.body,
                is_read=n.is_read,
                payload=n.payload,
                created_at=n.created_at,
            )
            for n in output.notifications
        ],
        total=output.total,
        unread=output.unread,
    )


@router.post("/{notification_id}/read", status_code=200)
async def mark_read(
    notification_id: str,
    current_user: UserId = Depends(get_current_user),
    uc: MarkNotificationReadUseCase = Depends(get_mark_notification_read_uc),
) -> dict:
    result = await uc(
        MarkNotificationReadInput(
            notification_id=notification_id,
            user_id=current_user,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return {"read": True}


@router.post("/read-all", status_code=200)
async def mark_all_read(
    current_user: UserId = Depends(get_current_user),
    uc: MarkAllNotificationsReadUseCase = Depends(get_mark_all_notifications_read_uc),
) -> dict:
    result = await uc(MarkAllNotificationsReadInput(user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return {"updated": result.unwrap().updated}


@router.delete("/{notification_id}", status_code=200)
async def delete_notification(
    notification_id: str,
    current_user: UserId = Depends(get_current_user),
    uc: DeleteNotificationUseCase = Depends(get_delete_notification_uc),
) -> dict:
    result = await uc(
        DeleteNotificationInput(
            notification_id=notification_id,
            user_id=current_user,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return {}


notifications_pref_router = APIRouter(prefix="/users/me/notification-preferences", tags=["notifications"])


@notifications_pref_router.get("", response_model=NotificationPreferencesOut)
async def get_preferences(
    current_user: UserId = Depends(get_current_user),
    uc: GetNotificationPreferencesUseCase = Depends(get_notification_prefs_uc),
) -> NotificationPreferencesOut:
    result = await uc(GetNotificationPreferencesInput(user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return NotificationPreferencesOut(
        preferences=[NotificationPreferenceOut(type=p.type, enabled=p.enabled) for p in result.unwrap().preferences],
    )


@notifications_pref_router.put("", response_model=NotificationPreferenceOut)
async def update_preferences(
    body: UpdateNotificationPreferenceIn,
    current_user: UserId = Depends(get_current_user),
    uc: UpdateNotificationPreferenceUseCase = Depends(get_update_notification_prefs_uc),
) -> NotificationPreferenceOut:
    result = await uc(
        UpdatePreferenceInput(
            user_id=current_user,
            type=body.type,
            enabled=body.enabled,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return NotificationPreferenceOut(type=result.unwrap().type, enabled=result.unwrap().enabled)
