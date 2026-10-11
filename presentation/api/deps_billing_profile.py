"""presentation/api/deps_billing_profile.py.

Billing and profile use case providers.
Extracted from deps_features.py in Stage 2.3.
"""

from __future__ import annotations

from fastapi import Depends

from application.ports.external.billing_port import BillingPort
from application.ports.external.quota_port import QuotaPort
from application.use_cases.billing.create_checkout_uc import CreateCheckoutUseCase
from application.use_cases.billing.get_billing_history_uc import GetBillingHistoryUseCase
from application.use_cases.billing.get_current_plan_uc import GetCurrentPlanUseCase
from application.use_cases.billing.handle_webhook_uc import HandleWebhookUseCase
from application.use_cases.billing.list_available_tiers_uc import ListAvailableTiersUseCase
from application.use_cases.billing.select_tier_uc import SelectTierUseCase
from application.use_cases.profile.get_login_history_use_case import GetLoginHistoryUseCase
from application.use_cases.profile.get_preferences_use_case import GetPreferencesUseCase
from application.use_cases.profile.get_profile_use_case import GetProfileUseCase
from application.use_cases.profile.get_user_activity_use_case import GetUserActivityUseCase
from application.use_cases.profile.get_user_stats_use_case import GetUserStatsUseCase
from application.use_cases.profile.update_preferences_use_case import UpdatePreferencesUseCase
from application.use_cases.profile.update_profile_use_case import UpdateProfileUseCase
from application.use_cases.profile.upload_avatar_use_case import UploadAvatarUseCase
from presentation.api.deps_core import get_container, resolve_dep


def get_select_tier_uc(container: object = Depends(get_container)) -> SelectTierUseCase:
    return resolve_dep(container, SelectTierUseCase, "SelectTierUseCase")


def get_current_plan_uc(container: object = Depends(get_container)) -> GetCurrentPlanUseCase:
    return resolve_dep(container, GetCurrentPlanUseCase, "GetCurrentPlanUseCase")


def get_list_tiers_uc(container: object = Depends(get_container)) -> ListAvailableTiersUseCase:
    return resolve_dep(container, ListAvailableTiersUseCase, "ListAvailableTiersUseCase")


def get_create_checkout_uc(container: object = Depends(get_container)) -> CreateCheckoutUseCase:
    return resolve_dep(container, CreateCheckoutUseCase, "CreateCheckoutUseCase")


def get_handle_webhook_uc(container: object = Depends(get_container)) -> HandleWebhookUseCase:
    return resolve_dep(container, HandleWebhookUseCase, "HandleWebhookUseCase")


def get_billing_history_uc(container: object = Depends(get_container)) -> GetBillingHistoryUseCase:
    return resolve_dep(container, GetBillingHistoryUseCase, "GetBillingHistoryUseCase")


def get_billing_port(container: object = Depends(get_container)) -> BillingPort:
    return resolve_dep(container, BillingPort, "BillingPort")  # type: ignore[type-abstract]


def get_quota_port(container: object = Depends(get_container)) -> QuotaPort:
    return resolve_dep(container, QuotaPort, "QuotaPort")  # type: ignore[type-abstract]


def get_get_profile_use_case(container: object = Depends(get_container)) -> GetProfileUseCase:
    return resolve_dep(container, GetProfileUseCase, "GetProfileUseCase")


def get_update_profile_use_case(container: object = Depends(get_container)) -> UpdateProfileUseCase:
    return resolve_dep(container, UpdateProfileUseCase, "UpdateProfileUseCase")


def get_user_stats_use_case(container: object = Depends(get_container)) -> GetUserStatsUseCase:
    return resolve_dep(container, GetUserStatsUseCase, "GetUserStatsUseCase")


def get_user_activity_use_case(container: object = Depends(get_container)) -> GetUserActivityUseCase:
    return resolve_dep(container, GetUserActivityUseCase, "GetUserActivityUseCase")


def get_upload_avatar_use_case(container: object = Depends(get_container)) -> UploadAvatarUseCase:
    return resolve_dep(container, UploadAvatarUseCase, "UploadAvatarUseCase")


def get_login_history_use_case(container: object = Depends(get_container)) -> GetLoginHistoryUseCase:
    return resolve_dep(container, GetLoginHistoryUseCase, "GetLoginHistoryUseCase")


def get_preferences_use_case(container: object = Depends(get_container)) -> GetPreferencesUseCase:
    return resolve_dep(container, GetPreferencesUseCase, "GetPreferencesUseCase")


def get_update_preferences_use_case(container: object = Depends(get_container)) -> UpdatePreferencesUseCase:
    return resolve_dep(container, UpdatePreferencesUseCase, "UpdatePreferencesUseCase")
