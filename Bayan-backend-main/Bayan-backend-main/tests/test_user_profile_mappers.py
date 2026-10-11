from __future__ import annotations

from datetime import UTC, datetime

from domain.entities.user_profile import UserProfile
from infrastructure.adapters._mappers import (
    user_profile_from_orm,
    user_profile_to_orm,
)
from infrastructure.database.auth_models import UserProfileModel
from shared.ids import UserId

_NOW = datetime.now(UTC)
_USER_ID = UserId("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
_TENANT_ID = "1234567890abcdef1234567890abcdef"


def _model(prefs: dict | None = None) -> UserProfileModel:
    return UserProfileModel(
        user_id=str(_USER_ID),
        tenant_id=_TENANT_ID,
        bio="hello",
        preferences=prefs,
        created_at=_NOW,
    )


def test_from_orm_keeps_full_preferences_dict() -> None:
    prefs = {
        "preferred_style": "عادي",
        "favorite_genre": "علمي",
        "reading_history": False,
        "usage_data": False,
        "personalized_ads": True,
        "share_reading": False,
        "save_history": False,
        "use_recommendations": False,
        "show_activity": True,
    }
    entity = user_profile_from_orm(_model(prefs))
    assert entity.preferences == prefs
    assert entity.preferred_style == "عادي"
    assert entity.favorite_genre == "علمي"


def test_from_orm_empty_preferences() -> None:
    entity = user_profile_from_orm(_model({}))
    assert entity.preferences == {}
    assert entity.preferred_style == "عادي"
    assert entity.favorite_genre is None


def test_to_orm_preserves_full_preferences_dict() -> None:
    entity = UserProfile(
        tenant_id=_TENANT_ID,
        user_id=_USER_ID,
        bio="hello",
        preferred_style="عادي",
        favorite_genre="علمي",
        preferences={
            "reading_history": False,
            "personalized_ads": True,
            "show_activity": True,
        },
        created_at=_NOW,
    )
    vals = user_profile_to_orm(entity)
    assert vals["preferences"]["reading_history"] is False
    assert vals["preferences"]["personalized_ads"] is True
    assert vals["preferences"]["show_activity"] is True
    assert vals["preferences"]["preferred_style"] == "عادي"
    assert vals["preferences"]["favorite_genre"] == "علمي"


def test_round_trip_preserves_preferences() -> None:
    prefs = {
        "preferred_style": "م Dens",
        "favorite_genre": "فلسفة",
        "usage_data": False,
        "personalized_ads": True,
    }
    entity = user_profile_from_orm(_model(prefs))
    vals = user_profile_to_orm(entity)
    assert vals["preferences"] == prefs
