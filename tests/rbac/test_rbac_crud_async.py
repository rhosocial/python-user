# tests/rhosocial/activerecord_test/rbac/test_rbac_crud_async.py
"""Async identity CRUD (mirror of test_rbac_crud.py)."""

import pytest

from rhosocial.activerecord.backend.errors import IntegrityError

from rhosocial.user_app.profile import (
    user_info_async, find_by_username_async, find_by_email_async,
    update_identity_async, delete_user_async,
)
from rhosocial.user.models.identity.models import AsyncUser

from helpers import make_user_async


class TestAsyncCRUD:

    @pytest.mark.asyncio
    async def test_user_and_profile_round_trip(self, async_db):
        u = await make_user_async("alice", "alice@example.io",
                                  display_name="Alice")
        assert u.id is not None

        info = await user_info_async(u)
        assert info.username == "alice"
        assert info.email == "alice@example.io"
        assert info.display_name == "Alice"

        await update_identity_async(u, display_name="Alice A.")
        assert (await user_info_async(u)).display_name == "Alice A."

    @pytest.mark.asyncio
    async def test_duplicate_username_rejected(self, async_db):
        await make_user_async("alice", "a@example.io")
        with pytest.raises(IntegrityError):
            await make_user_async("alice", "other@example.io")

    @pytest.mark.asyncio
    async def test_find_by_username_and_email(self, async_db):
        await make_user_async("alice", "a@example.io")
        await make_user_async("bob", "b@example.io")
        found = await find_by_username_async("alice")
        assert found.id is not None
        assert (await find_by_email_async("a@example.io")).id == found.id
        assert await find_by_username_async("nobody") is None

    @pytest.mark.asyncio
    async def test_delete_user_removes_profile(self, async_db):
        u = await make_user_async("alice")
        assert await AsyncUser.find_one(u.id) is not None
        await delete_user_async(u)
        assert await AsyncUser.find_one(u.id) is None
        assert await find_by_username_async("alice") is None
