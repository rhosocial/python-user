# tests/user_app/test_contacts.py
"""Phone, sensitive fields and registered social accounts."""

from __future__ import annotations

import pytest

from rhosocial.user.app.local.contacts import (
    AsyncUserContact,
    AsyncUserSocialAccount,
    UserContact,
    UserSensitive,
    mask_national_id,
    normalize_phone,
    normalize_social_provider,
    register_social_account_async,
)


def test_phone_and_social_values_are_validated():
    assert normalize_phone("+86 138-0000-0001") == "+8613800000001"
    assert normalize_social_provider("GitHub") == "github"

    with pytest.raises(ValueError):
        normalize_phone("not-a-phone")


def test_national_id_is_masked_to_the_last_four():
    assert mask_national_id("110101199001010011").endswith("0011")
    assert "110101" not in mask_national_id("110101199001010011")


@pytest.mark.asyncio
async def test_social_registration_is_idempotent(db, seeded):
    from rhosocial.user.identity.models import AsyncUser

    user = await AsyncUser.find_one(seeded["user_id"])

    first = await register_social_account_async(user, "GitHub", "alice-chen")
    second = await register_social_account_async(
        user, "github", "alice-chen-2", display_name="Alice"
    )

    assert first.id == second.id
    rows = await AsyncUserSocialAccount.query().all()
    assert len(rows) == 1
    assert rows[0].handle == "alice-chen-2"
    assert rows[0].link_state == "registered"


@pytest.mark.asyncio
async def test_application_tables_are_created_by_the_migration(db):
    assert await AsyncUserContact.query().count() == 0
    assert await AsyncUserSocialAccount.query().count() == 0


def test_sensitive_model_keeps_the_payload_apart():
    assert UserSensitive.table_name() == "app_user_sensitive"
    assert UserContact.table_name() == "app_user_contacts"
