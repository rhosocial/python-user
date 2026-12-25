# tests/rbac/test_session_epoch.py
"""The session epoch is the revocation mechanism, not a timestamp.

``set_password`` creates a password and rotates it; both move the account's
epoch forward inside the same transaction. A cookie signed under the previous
epoch is then refused even though its signature and expiry are intact.
"""

import pytest

from rhosocial.user.identity.models import AsyncUser, User
from rhosocial.user.identity.password import set_password, set_password_async
from rhosocial.user.identity.session import (
    AsyncLocalSessionVerifier,
    AsyncSessionEpoch,
    AsyncUserAccountSource,
    LocalSessionCodec,
    LocalSessionVerifier,
    SessionEpoch,
    UserAccountSource,
)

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
