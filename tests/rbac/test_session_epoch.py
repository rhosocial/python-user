# tests/rbac/test_session_epoch.py
"""The session epoch is the revocation mechanism, not a timestamp.

``set_password`` creates a password and rotates it; both move the account's
epoch forward inside the same transaction. A cookie signed under the previous
epoch is then refused even though its signature and expiry are intact.

A profile *status* is the second revocation trigger, and it has the same rule:
every transition (either direction, and any value an application adds) moves
the epoch in the same transaction as the profile write.  Otherwise a
``disable -> enable`` cycle would revalidate the cookies handed out before the
disable.  A write that keeps the same value moves nothing, and the non-status
attributes never touch the epoch at all.
"""

import pytest

from rhosocial.user.models.identity.models import AsyncUser, User
from rhosocial.user.models.identity.password import set_password, set_password_async
from rhosocial.user.models.identity.profile import (
    AsyncProfileRecord,
    ProfileRecord,
    set_profile_status,
    set_profile_status_async,
    update_identity,
    update_identity_async,
)
from rhosocial.user.identity.session import (
    ACTIVE_STATUS,
    AsyncLocalSessionVerifier,
    AsyncSessionEpoch,
    AsyncUserAccountSource,
    DISABLED_STATUS,
    LocalSessionCodec,
    LocalSessionVerifier,
    SessionEpoch,
    UserAccountSource,
)
from rhosocial.user_app.profile import AsyncUserInfo, UserInfo

from helpers import make_user, make_user_async

SECRET = "epoch-test-secret"


def _cookie(user_id: int, epoch: int) -> str:
    return LocalSessionCodec.encode(
        subject=str(user_id), session_epoch=epoch, secret=SECRET,
        ttl_seconds=300,
    )


class TestSyncSessionEpoch:
    def test_a_new_account_starts_at_zero(self, sync_db):
        user = make_user("alice")
        assert User.find_one(user.id).session_epoch == 0

    def test_set_password_moves_the_epoch(self, sync_db):
        user = make_user("alice")
        set_password(user, "pw-one")
        assert User.find_one(user.id).session_epoch == 1
        set_password(user, "pw-two")
        assert User.find_one(user.id).session_epoch == 2

    def test_a_cookie_from_before_the_password_is_refused(self, sync_db):
        user = make_user("alice")
        set_password(user, "pw-one")
        old = _cookie(user.id, epoch=0)
        current = _cookie(user.id, epoch=1)
        verifier = LocalSessionVerifier(SECRET, UserAccountSource(require_profile=False))

        assert verifier.verify(old) is None
        assert verifier.verify(current) is not None

    def test_a_deactivation_is_expressed_as_an_epoch_bump(self, sync_db):
        user = make_user("alice")
        set_password(user, "pw-one")
        token = _cookie(user.id, epoch=1)
        verifier = LocalSessionVerifier(SECRET, UserAccountSource(require_profile=False))
        assert verifier.verify(token) is not None

        SessionEpoch.bump(user)  # what rar-user user deactivate does
        assert verifier.verify(token) is None


class TestAsyncSessionEpoch:
    @pytest.mark.asyncio
    async def test_set_password_moves_the_epoch(self, async_db):
        user = await make_user_async("alice")
        await set_password_async(user, "pw-one")
        row = await AsyncUser.find_one(user.id)
        assert row.session_epoch == 1

    @pytest.mark.asyncio
    async def test_a_cookie_from_before_the_password_is_refused(self, async_db):
        user = await make_user_async("alice")
        await set_password_async(user, "pw-one")
        old = _cookie(user.id, epoch=0)
        current = _cookie(user.id, epoch=1)
        verifier = AsyncLocalSessionVerifier(SECRET, AsyncUserAccountSource(require_profile=False))

        assert await verifier.verify(old) is None
        assert await verifier.verify(current) is not None

    @pytest.mark.asyncio
    async def test_a_deactivation_is_expressed_as_an_epoch_bump(self, async_db):
        user = await make_user_async("alice")
        await set_password_async(user, "pw-one")
        token = _cookie(user.id, epoch=1)
        verifier = AsyncLocalSessionVerifier(SECRET, AsyncUserAccountSource(require_profile=False))
        assert await verifier.verify(token) is not None

        await AsyncSessionEpoch.bump(user)
        assert await verifier.verify(token) is None


class TestSyncStatusTransition:
    """A status change is a revocation, whatever the direction."""

    def test_a_disable_then_an_enable_still_refuses_the_old_cookie(self, sync_db):
        user = make_user("alice")
        set_password(user, "pw-one")
        issued_under = User.find_one(user.id).session_epoch
        cookie = _cookie(user.id, issued_under)
        verifier = LocalSessionVerifier(SECRET, UserAccountSource(status_model=UserInfo))
        assert verifier.verify(cookie) is not None

        set_profile_status(user, DISABLED_STATUS)
        assert User.find_one(user.id).session_epoch == issued_under + 1
        assert verifier.verify(cookie) is None  # refused while disabled

        set_profile_status(user, ACTIVE_STATUS)
        assert User.find_one(user.id).session_epoch == issued_under + 2
        # Re-enabling does not resurrect what the disable revoked.
        assert verifier.verify(cookie) is None

        fresh = _cookie(user.id, issued_under + 2)
        assert verifier.verify(fresh) is not None

    def test_a_redundant_status_write_moves_nothing(self, sync_db):
        user = make_user("alice")
        set_password(user, "pw-one")
        before = User.find_one(user.id).session_epoch
        cookie = _cookie(user.id, before)
        verifier = LocalSessionVerifier(SECRET, UserAccountSource(status_model=UserInfo))

        set_profile_status(user, ACTIVE_STATUS)
        assert User.find_one(user.id).session_epoch == before
        assert verifier.verify(cookie) is not None

        set_profile_status(user, DISABLED_STATUS)
        after_disable = User.find_one(user.id).session_epoch
        set_profile_status(user, DISABLED_STATUS)
        assert User.find_one(user.id).session_epoch == after_disable == before + 1

    def test_a_non_status_update_leaves_the_epoch_alone(self, sync_db):
        user = make_user("alice")
        set_password(user, "pw-one")
        before = User.find_one(user.id).session_epoch
        cookie = _cookie(user.id, before)
        verifier = LocalSessionVerifier(SECRET, UserAccountSource(status_model=UserInfo))

        update_identity(user, display_name="Alice Liddell", email="alice@new.example")
        assert User.find_one(user.id).session_epoch == before
        assert verifier.verify(cookie) is not None

    def test_update_with_a_status_is_the_same_transition(self, sync_db):
        """The reported gap: ``update(status=...)`` must not bypass the bump."""
        user = make_user("alice")
        set_password(user, "pw-one")
        before = User.find_one(user.id).session_epoch
        cookie = _cookie(user.id, before)
        verifier = LocalSessionVerifier(SECRET, UserAccountSource(status_model=UserInfo))

        update_identity(user, status=DISABLED_STATUS, display_name="Alice")
        assert User.find_one(user.id).session_epoch == before + 1
        assert verifier.verify(cookie) is None

        update_identity(user, status=ACTIVE_STATUS)
        assert User.find_one(user.id).session_epoch == before + 2
        assert verifier.verify(cookie) is None

    def test_an_application_status_is_a_transition_too(self, sync_db):
        """No allow-list: a value this module has never heard of still revokes."""
        user = make_user("alice")
        set_password(user, "pw-one")
        before = User.find_one(user.id).session_epoch
        cookie = _cookie(user.id, before)
        verifier = LocalSessionVerifier(SECRET, UserAccountSource(status_model=UserInfo))

        set_profile_status(user, "locked")
        assert User.find_one(user.id).session_epoch == before + 1
        assert verifier.verify(cookie) is None

        set_profile_status(user, ACTIVE_STATUS)
        assert User.find_one(user.id).session_epoch == before + 2
        assert verifier.verify(cookie) is None

    def test_a_failed_bump_rolls_the_status_write_back(self, sync_db, monkeypatch):
        """The two writes are one transaction: neither survives alone."""
        user = make_user("alice")
        set_password(user, "pw-one")
        before = User.find_one(user.id).session_epoch

        def refuse(_user):
            raise RuntimeError("bump refused")

        monkeypatch.setattr(SessionEpoch, "bump", staticmethod(refuse))
        with pytest.raises(RuntimeError):
            ProfileRecord.set_status(user, DISABLED_STATUS)

        assert User.find_one(user.id).session_epoch == before
        assert UserInfo.find_one(user.id).status == ACTIVE_STATUS


class TestAsyncStatusTransition:
    @pytest.mark.asyncio
    async def test_a_disable_then_an_enable_still_refuses_the_old_cookie(self, async_db):
        user = await make_user_async("alice")
        await set_password_async(user, "pw-one")
        issued_under = (await AsyncUser.find_one(user.id)).session_epoch
        cookie = _cookie(user.id, issued_under)
        verifier = AsyncLocalSessionVerifier(
            SECRET, AsyncUserAccountSource(status_model=AsyncUserInfo)
        )
        assert await verifier.verify(cookie) is not None

        await set_profile_status_async(user, DISABLED_STATUS)
        assert (await AsyncUser.find_one(user.id)).session_epoch == issued_under + 1
        assert await verifier.verify(cookie) is None

        await set_profile_status_async(user, ACTIVE_STATUS)
        assert (await AsyncUser.find_one(user.id)).session_epoch == issued_under + 2
        assert await verifier.verify(cookie) is None

    @pytest.mark.asyncio
    async def test_a_redundant_status_write_moves_nothing(self, async_db):
        user = await make_user_async("alice")
        await set_password_async(user, "pw-one")
        before = (await AsyncUser.find_one(user.id)).session_epoch

        await set_profile_status_async(user, ACTIVE_STATUS)
        assert (await AsyncUser.find_one(user.id)).session_epoch == before

        await set_profile_status_async(user, DISABLED_STATUS)
        after_disable = (await AsyncUser.find_one(user.id)).session_epoch
        await set_profile_status_async(user, DISABLED_STATUS)
        assert (await AsyncUser.find_one(user.id)).session_epoch == after_disable

    @pytest.mark.asyncio
    async def test_update_with_a_status_is_the_same_transition(self, async_db):
        user = await make_user_async("alice")
        await set_password_async(user, "pw-one")
        before = (await AsyncUser.find_one(user.id)).session_epoch
        cookie = _cookie(user.id, before)
        verifier = AsyncLocalSessionVerifier(
            SECRET, AsyncUserAccountSource(status_model=AsyncUserInfo)
        )
        assert await verifier.verify(cookie) is not None

        await update_identity_async(user, status=DISABLED_STATUS)
        assert (await AsyncUser.find_one(user.id)).session_epoch == before + 1
        assert await verifier.verify(cookie) is None

        await update_identity_async(user, status=ACTIVE_STATUS, display_name="Alice")
        assert (await AsyncUser.find_one(user.id)).session_epoch == before + 2
        assert await verifier.verify(cookie) is None

    @pytest.mark.asyncio
    async def test_a_failed_bump_rolls_the_status_write_back(
        self, async_db, monkeypatch
    ):
        user = await make_user_async("alice")
        await set_password_async(user, "pw-one")
        before = (await AsyncUser.find_one(user.id)).session_epoch

        async def refuse(_user):
            raise RuntimeError("bump refused")

        monkeypatch.setattr(AsyncSessionEpoch, "bump", staticmethod(refuse))
        with pytest.raises(RuntimeError):
            await AsyncProfileRecord.set_status(user, DISABLED_STATUS)

        assert (await AsyncUser.find_one(user.id)).session_epoch == before
        assert (await AsyncUserInfo.find_one(user.id)).status == ACTIVE_STATUS

    @pytest.mark.asyncio
    async def test_the_management_operation_bumps_on_both_directions(self, async_db):
        """The web / REST / MCP path: one call, both directions."""
        from rhosocial.user_app.management import set_user_status_async

        user = await make_user_async("alice")
        await set_password_async(user, "pw-one")
        issued_under = (await AsyncUser.find_one(user.id)).session_epoch
        cookie = _cookie(user.id, issued_under)
        verifier = AsyncLocalSessionVerifier(
            SECRET, AsyncUserAccountSource(status_model=AsyncUserInfo)
        )
        assert await verifier.verify(cookie) is not None

        await set_user_status_async(user.id, DISABLED_STATUS)
        assert (await AsyncUser.find_one(user.id)).session_epoch == issued_under + 1
        assert await verifier.verify(cookie) is None

        await set_user_status_async(user.id, ACTIVE_STATUS)
        assert (await AsyncUser.find_one(user.id)).session_epoch == issued_under + 2
        assert await verifier.verify(cookie) is None
