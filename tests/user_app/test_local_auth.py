# tests/user_app/test_local_auth.py
"""The local credential store: hashed sessions, tokens, throttling and step-up."""

from __future__ import annotations

import pytest

from rhosocial.user.app.local.auth import (
    AccountDisabledError,
    InvalidCredentialsError,
    LoginThrottledError,
    authenticate_access_token_async,
    authenticate_session_async,
    change_password_async,
    create_access_token_async,
    create_session_async,
    elevate_session_async,
    hash_token,
    is_elevated,
    list_user_access_tokens_async,
    list_user_sessions_async,
    login_async,
    revoke_access_token_async,
    revoke_other_sessions_async,
    revoke_session_async,
    revoke_session_by_id_async,
)
from rhosocial.user.app.local.profile import user_info_async

ADMIN_PASSWORD = "correct horse battery"


async def test_login_stores_only_digests(db, admin):
    issued = await login_async("admin", ADMIN_PASSWORD)

    assert issued.raw_token.startswith("rs_s_")
    assert issued.csrf_token.startswith("rs_c_")
    assert issued.session.token_hash == hash_token(issued.raw_token)
    assert issued.session.token_hash != issued.raw_token
    assert issued.session.csrf_hash == hash_token(issued.csrf_token)
    assert issued.session.csrf_hash != issued.csrf_token

    authenticated = await authenticate_session_async(issued.raw_token)
    assert authenticated is not None
    assert authenticated.user.id == admin.id


async def test_the_password_is_never_stored_in_plaintext(db, admin):
    from rhosocial.user.identity.password import AsyncPasswordAuth

    rows = await (
        AsyncPasswordAuth.query().where(AsyncPasswordAuth.c.user_id == admin.id).all()
    )
    assert rows
    for row in rows:
        assert row.secret_hash != ADMIN_PASSWORD
        assert row.secret_hash.startswith("scrypt$")


async def test_a_session_expires_and_a_revoked_one_is_refused(db, admin):
    expired = await create_session_async(admin, ttl_seconds=0)
    assert await authenticate_session_async(expired.raw_token) is None

    issued = await login_async("admin", ADMIN_PASSWORD)
    assert await revoke_session_async(issued.raw_token)
    assert await authenticate_session_async(issued.raw_token) is None
    # Revocation is idempotent: the row stays revoked.
    assert await revoke_session_async(issued.raw_token)
    assert await revoke_session_async("rs_s_not-a-real-token") is False


async def test_sessions_are_listed_and_revoked_per_user(db, admin):
    first = await login_async("admin", ADMIN_PASSWORD)
    second = await login_async("admin", ADMIN_PASSWORD)

    assert len(await list_user_sessions_async(admin.id)) == 2
    assert (
        await revoke_other_sessions_async(admin.id, keep_session_id=first.session.id)
        == 1
    )
    assert await authenticate_session_async(first.raw_token) is not None
    assert await authenticate_session_async(second.raw_token) is None
    assert (
        await revoke_session_by_id_async(second.session.id, user_id=admin.id + 1)
        is False
    )


async def test_a_disabled_account_cannot_sign_in_or_keep_a_session(db, admin):
    issued = await login_async("admin", ADMIN_PASSWORD)
    info = await user_info_async(admin)
    info.status = "disabled"
    await info.save()

    assert await authenticate_session_async(issued.raw_token) is None
    with pytest.raises(AccountDisabledError):
        await login_async("admin", ADMIN_PASSWORD)


async def test_wrong_credentials_are_generic_and_throttled(db, admin):
    for _attempt in range(5):
        with pytest.raises(InvalidCredentialsError):
            await login_async("admin", "wrong password")

    with pytest.raises(LoginThrottledError):
        await login_async("admin", ADMIN_PASSWORD)


async def test_access_tokens_are_named_hashed_and_revocable(db, admin):
    with pytest.raises(ValueError):
        await create_access_token_async(admin, "   ")

    issued = await create_access_token_async(admin, "ci", scopes="user.read")
    assert issued.raw_token.startswith("rs_t_")
    assert issued.token.token_hash == hash_token(issued.raw_token)
    authenticated = await authenticate_access_token_async(issued.raw_token)
    assert authenticated is not None and authenticated.user.id == admin.id

    listed = await list_user_access_tokens_async(admin.id)
    assert [row.id for row in listed] == [issued.token.id]
    assert (
        await revoke_access_token_async(issued.token.id, user_id=admin.id + 1) is False
    )
    assert await revoke_access_token_async(issued.token.id, user_id=admin.id)
    assert await authenticate_access_token_async(issued.raw_token) is None


async def test_an_access_token_is_not_a_session(db, admin):
    token = await create_access_token_async(admin, "ci")
    session = await login_async("admin", ADMIN_PASSWORD)

    assert await authenticate_session_async(token.raw_token) is None
    assert await authenticate_access_token_async(session.raw_token) is None


async def test_step_up_marks_the_session_for_a_short_while(db, admin):
    issued = await login_async("admin", ADMIN_PASSWORD)
    assert not is_elevated(issued.session)

    assert not await elevate_session_async(issued.session, "wrong password")
    assert not is_elevated(issued.session)
    assert await elevate_session_async(issued.session, ADMIN_PASSWORD, ttl_seconds=60)
    assert is_elevated(issued.session)


async def test_changing_the_password_checks_the_current_one(db, admin):
    with pytest.raises(InvalidCredentialsError):
        await change_password_async(admin, "wrong password", "a new password")
    with pytest.raises(ValueError):
        await change_password_async(admin, ADMIN_PASSWORD, "short")

    assert await change_password_async(admin, ADMIN_PASSWORD, "a new password")
    assert await login_async("admin", "a new password")
