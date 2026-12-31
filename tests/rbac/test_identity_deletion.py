# tests/rbac/test_identity_deletion.py
"""Deletion workflow: request -> complete, tombstones, events and audit rows.

The tests run against the selected backend with the whole optional identity
stack registered (profile / password / federation / deletion), so the purge
assertions describe what the workflow really removes.
"""

import pytest

from rhosocial.user import events
from rhosocial.user.audit import AsyncAuditLog, AuditLog
from rhosocial.user.models.identity import deletion
from rhosocial.user.models.identity.deletion import (
    SCOPE_EXTERNAL_IDENTITIES,
    STATE_COMPLETED,
    STATE_IN_PROGRESS,
    STATE_REJECTED,
    STATE_REQUESTED,
    TombstonedIdentityError,
    clear_tombstone,
    clear_tombstone_async,
    complete_deletion,
    complete_deletion_async,
    is_tombstoned,
    is_tombstoned_async,
    mark_forwarded,
    mark_forwarded_async,
    reject_deletion,
    request_deletion,
    request_deletion_async,
)
from rhosocial.user.models.identity.federation import (
    AsyncExternalIdentity,
    ExternalIdentity,
    link_external_identity,
    link_external_identity_async,
)
from rhosocial.user.models.identity.models import AsyncUser, User
from rhosocial.user.models.identity.password import set_password
from rhosocial.user_app.profile import user_info

from helpers import make_user, make_user_async


class _Collector:
    """Capture one event's payloads; unsubscribe explicitly in the test."""

    def __init__(self, event, *, asynchronous=False):
        self.payloads = []
        subscribe = events.subscribe_async if asynchronous else events.subscribe
        self._unsubscribe = subscribe(
            event, lambda **payload: self.payloads.append(payload)
        )

    def close(self):
        self._unsubscribe()


class TestSyncDeletion:

    def test_request_then_complete(self, sync_db):
        user = make_user("alice")
        link_external_identity(user, "keycloak", "alice-sub")
        set_password(user, "secret")
        requested = _Collector("user.deletion_requested")
        completed = _Collector("user.deletion_completed")
        try:
            request = request_deletion(user.id, requested_by=user.id, reason="erase me")
            assert request.state == STATE_REQUESTED
            assert request.completed_at is None
            assert requested.payloads[0]["entity_id"] == user.id

            request = mark_forwarded(request)
            assert request.state == STATE_IN_PROGRESS

            counts = complete_deletion(request, actor_user_id=user.id)
        finally:
            requested.close()
            completed.close()

        assert counts["users"] == 1
        assert counts["external_identities"] == 1
        assert User.find_one(user.id) is None
        assert user_info(user) is None
        assert ExternalIdentity.query().count() == 0
        assert is_tombstoned("keycloak", "alice-sub")
        assert request.state == STATE_COMPLETED
        assert request.completed_at is not None
        assert completed.payloads[0]["entity_id"] == user.id

        actions = {row.action for row in AuditLog.query().all()}
        assert "user.deletion_requested" in actions
        assert "user.deletion_completed" in actions

    def test_tombstone_blocks_relink(self, sync_db):
        user = make_user("alice")
        link_external_identity(user, "keycloak", "shared-sub")
        request_deletion(user.id)
        complete_deletion(deletion.DeletionRequest.query().all()[0])

        other = make_user("bob")
        with pytest.raises(TombstonedIdentityError):
            link_external_identity(other, "keycloak", "shared-sub")

    def test_re_registration_needs_an_explicit_tombstone_clear(self, sync_db):
        user = make_user("alice")
        link_external_identity(user, "keycloak", "sub-1")
        request_deletion(user.id)
        complete_deletion(deletion.DeletionRequest.query().all()[0])

        other = make_user("bob")
        assert is_tombstoned("keycloak", "sub-1")
        assert clear_tombstone("keycloak", "sub-1") == 1
        assert not is_tombstoned("keycloak", "sub-1")
        row = link_external_identity(other, "keycloak", "sub-1")
        assert row.user_id == other.id

    def test_another_user_is_untouched(self, sync_db):
        alice = make_user("alice")
        bob = make_user("bob")
        link_external_identity(alice, "keycloak", "alice-sub")
        link_external_identity(bob, "keycloak", "bob-sub")

        request_deletion(alice.id)
        complete_deletion(deletion.DeletionRequest.query().all()[0])

        assert User.find_one(bob.id) is not None
        assert user_info(bob) is not None
        assert not is_tombstoned("keycloak", "bob-sub")
        assert ExternalIdentity.query().count() == 1

    def test_scope_external_identities_keeps_the_user_row(self, sync_db):
        user = make_user("alice")
        link_external_identity(user, "keycloak", "alice-sub")

        request = request_deletion(user.id, scope=SCOPE_EXTERNAL_IDENTITIES)
        counts = complete_deletion(request)

        assert counts["external_identities"] == 1
        assert "users" not in counts
        assert User.find_one(user.id) is not None
        assert is_tombstoned("keycloak", "alice-sub")

    def test_invalid_transitions_are_refused(self, sync_db):
        user = make_user("alice")
        request = request_deletion(user.id)
        reject_deletion(request)
        assert request.state == STATE_REJECTED
        with pytest.raises(ValueError):
            complete_deletion(request)
        with pytest.raises(ValueError):
            mark_forwarded(request)

    def test_unknown_scope_is_refused(self, sync_db):
        user = make_user("alice")
        with pytest.raises(ValueError):
            request_deletion(user.id, scope="everything")


class TestAsyncDeletion:

    @pytest.mark.asyncio
    async def test_request_then_complete(self, async_db):
        user = await make_user_async("alice")
        await link_external_identity_async(user, "keycloak", "alice-sub")
        requested = _Collector("user.deletion_requested", asynchronous=True)
        completed = _Collector("user.deletion_completed", asynchronous=True)
        try:
            request = await request_deletion_async(user.id, requested_by=user.id)
            assert request.state == STATE_REQUESTED
            request = await mark_forwarded_async(request)
            counts = await complete_deletion_async(request, actor_user_id=user.id)
        finally:
            requested.close()
            completed.close()

        assert counts["users"] == 1
        assert counts["external_identities"] == 1
        assert await AsyncUser.find_one(user.id) is None
        assert await AsyncExternalIdentity.query().count() == 0
        assert await is_tombstoned_async("keycloak", "alice-sub")
        assert request.state == STATE_COMPLETED
        assert request.completed_at is not None
        assert requested.payloads[0]["entity_id"] == user.id
        assert completed.payloads[0]["entity_id"] == user.id

        rows = await AsyncAuditLog.query().all()
        actions = {row.action for row in rows}
        assert "user.deletion_requested" in actions
        assert "user.deletion_completed" in actions

    @pytest.mark.asyncio
    async def test_tombstone_blocks_relink(self, async_db):
        user = await make_user_async("alice")
        await link_external_identity_async(user, "keycloak", "shared-sub")
        request = await request_deletion_async(user.id)
        await complete_deletion_async(request)

        other = await make_user_async("bob")
        with pytest.raises(TombstonedIdentityError):
            await link_external_identity_async(other, "keycloak", "shared-sub")

        assert await clear_tombstone_async("keycloak", "shared-sub") == 1
        row = await link_external_identity_async(other, "keycloak", "shared-sub")
        assert row.user_id == other.id
