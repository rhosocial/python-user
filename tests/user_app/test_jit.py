# tests/user_app/test_jit.py
"""First-login JIT: ``(keycloak, sub)`` -> one local user, created once."""

from __future__ import annotations

import pytest
from rhosocial.user.models.identity import federation
from rhosocial.user_app.management import update_user_profile_async
from rhosocial.user_app.web import LoginRefused, _ensure_local_user

CLAIMS = {
    "sub": "jit-alice-sub",
    "preferred_username": "jit-alice",
    "email": "jit-alice@example.io",
    "name": "JIT Alice",
}


async def test_the_first_login_creates_the_user_and_the_link(db):
    user = await _ensure_local_user(CLAIMS)

    assert user.id is not None
    linked = await federation.find_user_by_external_identity_async(
        federation.PROVIDER_KEYCLOAK, CLAIMS["sub"]
    )
    assert linked is not None and linked.id == user.id


async def test_a_second_login_reuses_the_same_row(db):
    first = await _ensure_local_user(CLAIMS)
    second = await _ensure_local_user(CLAIMS)

    assert second.id == first.id


async def test_a_different_subject_is_a_different_user(db):
    first = await _ensure_local_user(CLAIMS)
    other = await _ensure_local_user(
        {
            "sub": "jit-bob-sub",
            "preferred_username": "jit-bob",
            "email": "jit-bob@example.io",
        }
    )

    assert other.id != first.id


async def test_a_disabled_user_cannot_sign_in(db):
    user = await _ensure_local_user(CLAIMS)
    await update_user_profile_async(user.id, status="disabled")

    with pytest.raises(LoginRefused):
        await _ensure_local_user(CLAIMS)


async def test_verified_email_links_an_existing_local_user(db):
    from rhosocial.user_app.profile import create_user_async

    existing = await create_user_async("verified-alice", "verified@example.io")

    linked = await _ensure_local_user(
        {
            "sub": "verified-sub",
            "preferred_username": "kc-verified",
            "email": "verified@example.io",
            "email_verified": True,
        }
    )

    assert linked.id == existing.id


async def test_unverified_email_never_takes_over_an_existing_account(db):
    from rhosocial.user_app.profile import create_user_async, user_info_async

    existing = await create_user_async("victim", "victim@example.io")

    other = await _ensure_local_user(
        {
            "sub": "unverified-sub",
            "preferred_username": "victim",
            "email": "victim@example.io",
            "email_verified": False,
        }
    )

    assert other.id != existing.id
    assert (await user_info_async(other)).email != "victim@example.io"
