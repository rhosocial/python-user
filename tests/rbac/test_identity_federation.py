# tests/rhosocial/activerecord_test/rbac/test_identity_federation.py
"""External identity links: global uniqueness, lookup, list, unlink."""

import pytest

from rhosocial.user.models.identity.federation import (
    link_external_identity, find_user_by_external_identity,
    list_external_identities, unlink_external_identity,
    link_external_identity_async, find_user_by_external_identity_async,
    unlink_external_identity_async,
)

from helpers import make_user, make_user_async


class TestSyncFederation:

    def test_link_find_round_trip(self, sync_db):
        u = make_user("alice")
        row = link_external_identity(u, "github", "alice-gh",
                                     display_name="Alice GH")
        assert row.user_id == u.id

        found = find_user_by_external_identity("github", "alice-gh")
        assert found.id == u.id

    def test_duplicate_subject_rejected(self, sync_db):
        u1 = make_user("alice")
        u2 = make_user("bob")
        link_external_identity(u1, "github", "shared-gh")
        with pytest.raises(ValueError):
            link_external_identity(u2, "github", "shared-gh")

    def test_different_providers_same_subject_allowed(self, sync_db):
        u = make_user("alice")
        link_external_identity(u, "github", "42")
        link_external_identity(u, "gitlab", "42")
        assert len(list_external_identities(u)) == 2

    def test_unlink_and_list(self, sync_db):
        u = make_user("alice")
        link_external_identity(u, "github", "a-gh")
        link_external_identity(u, "google", "a-google")
        assert len(list_external_identities(u)) == 2

        assert unlink_external_identity(u, "github", "a-gh") == 1
        assert len(list_external_identities(u)) == 1
        assert find_user_by_external_identity("github", "a-gh") is None


class TestAsyncFederation:

    @pytest.mark.asyncio
    async def test_link_find_round_trip(self, async_db):
        u = await make_user_async("alice")
        row = await link_external_identity_async(u, "github", "alice-gh")
        assert row.user_id == u.id
        found = await find_user_by_external_identity_async(
            "github", "alice-gh")
        assert found.id == u.id

    @pytest.mark.asyncio
    async def test_duplicate_subject_rejected(self, async_db):
        u1 = await make_user_async("alice")
        u2 = await make_user_async("bob")
        await link_external_identity_async(u1, "github", "shared-gh")
        with pytest.raises(ValueError):
            await link_external_identity_async(u2, "github", "shared-gh")

    @pytest.mark.asyncio
    async def test_unlink(self, async_db):
        u = await make_user_async("alice")
        await link_external_identity_async(u, "github", "a-gh")
        assert await unlink_external_identity_async(u, "github", "a-gh") == 1
        assert await find_user_by_external_identity_async(
            "github", "a-gh") is None
