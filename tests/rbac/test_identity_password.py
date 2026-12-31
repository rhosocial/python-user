# tests/rhosocial/activerecord_test/rbac/test_identity_password.py
"""Password credential tests: hash format, set/check, rotation history."""

import pytest

from rhosocial.user.models.identity.password import (
    hash_secret, verify_secret, set_password, check_password,
    set_password_async, check_password_async, PasswordAuth,
    AsyncPasswordAuth,
)

from helpers import make_user, make_user_async


class TestHashPrimitives:

    def test_format_is_versioned_scrypt(self):
        encoded = hash_secret("secret")
        parts = encoded.split("$")
        assert len(parts) == 6
        assert parts[0] == "scrypt"

    def test_verify_round_trip(self):
        encoded = hash_secret("secret")
        assert verify_secret("secret", encoded) is True
        assert verify_secret("wrong", encoded) is False

    def test_verify_garbage_fail_closed(self):
        assert verify_secret("x", "not-a-hash") is False
        assert verify_secret("x", "scrypt$1$2$3") is False


class TestSyncPassword:

    def test_set_and_check(self, sync_db):
        u = make_user("alice")
        set_password(u, "pw-one")
        assert check_password(u, "pw-one") is True
        assert check_password(u, "pw-two") is False

    def test_rotation_preserves_history(self, sync_db):
        u = make_user("alice")
        set_password(u, "pw-one")
        set_password(u, "pw-two")

        rows = PasswordAuth.query().where(
            PasswordAuth.c.user_id == u.id).all()
        assert len(rows) == 2
        active = [r for r in rows if r.is_active]
        assert len(active) == 1
        assert check_password(u, "pw-two") is True
        assert check_password(u, "pw-one") is False

    def test_isolated_per_user(self, sync_db):
        u1 = make_user("alice")
        u2 = make_user("bob")
        set_password(u1, "a-pw")
        set_password(u2, "b-pw")
        assert check_password(u1, "a-pw") is True
        assert check_password(u1, "b-pw") is False


class TestAsyncPassword:

    @pytest.mark.asyncio
    async def test_set_and_check(self, async_db):
        u = await make_user_async("alice")
        await set_password_async(u, "pw-one")
        assert await check_password_async(u, "pw-one") is True
        assert await check_password_async(u, "pw-two") is False

    @pytest.mark.asyncio
    async def test_rotation_preserves_history(self, async_db):
        u = await make_user_async("alice")
        await set_password_async(u, "pw-one")
        await set_password_async(u, "pw-two")

        rows = await AsyncPasswordAuth.query().where(
            AsyncPasswordAuth.c.user_id == u.id).all()
        assert len(rows) == 2
        assert len([r for r in rows if r.is_active]) == 1
        assert await check_password_async(u, "pw-two") is True
