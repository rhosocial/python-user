# tests/user_app/test_preferences.py
"""Application-owned preference codes and the derived user model."""

import pytest

from rhosocial.user.app.local.models import AsyncAppUser
from rhosocial.user.app.local.preferences import (
    AsyncUserPreferences,
    ensure_preferences_async,
    get_preferences_async,
    normalize_currency,
    normalize_preference_locale,
    normalize_timezone,
    update_preferences_async,
)
from rhosocial.user.identity.models import AsyncUser


def test_canonical_value_validation():
    assert normalize_preference_locale("zh-CN") == "zh_CN"
    assert normalize_preference_locale("zh-TW") == "zh_CN"
    assert normalize_preference_locale("ar-EG") == "ar"
    assert normalize_preference_locale("fr-CA") == "fr"
    assert normalize_preference_locale("ru") == "ru"
    assert normalize_preference_locale("es-419") == "es"
    assert normalize_timezone("Asia/Shanghai") == "Asia/Shanghai"
    assert normalize_currency("cny") == "CNY"


def test_bootstrap_binds_the_preferences_model():
    from rhosocial.user.app.local.bootstrap import ASYNC_MODELS

    assert AsyncUserPreferences in ASYNC_MODELS


@pytest.mark.parametrize(
    "call,value",
    [
        (normalize_preference_locale, "de"),
        (normalize_timezone, "Mars/Olympus"),
        (normalize_currency, "RMB1"),
    ],
)
def test_invalid_values_are_rejected(call, value):
    with pytest.raises(ValueError):
        call(value)


@pytest.mark.asyncio
async def test_defaults_are_created_once(db, seeded):
    user = await AsyncUser.find_one(seeded["user_id"])
    first = await ensure_preferences_async(user)
    second = await ensure_preferences_async(user)

    assert first.user_id == second.user_id
    assert first.locale == "en"
    assert first.timezone == "UTC"
    assert first.currency == "USD"
    assert await AsyncUserPreferences.query().count() == 1


@pytest.mark.asyncio
async def test_updates_store_codes_not_labels(db, seeded):
    user = await AsyncUser.find_one(seeded["user_id"])
    await ensure_preferences_async(user)
    row = await update_preferences_async(
        user, locale="zh-CN", timezone="Asia/Shanghai", currency="cny"
    )

    assert (row.locale, row.timezone, row.currency) == ("zh_CN", "Asia/Shanghai", "CNY")
    stored = await get_preferences_async(user)
    assert stored.locale == "zh_CN"


@pytest.mark.asyncio
async def test_derived_user_exposes_both_relations(db, seeded):
    user = await AsyncAppUser.find_one(seeded["user_id"])
    info = await user.info()
    preferences = await user.preferences()

    assert info.username == "alice"
    assert preferences is not None
    assert preferences.locale == "en"
