# tests/identity/test_account_creation.py
"""Provisioning an account is one transaction, not three.

A signable-in account needs three rows that agree: the ``users`` anchor, the
``user_infos`` profile a standalone sign-in reads, and the ``password_auths``
credential.  Created through separate helpers, a failure in the last step
persists the first two — an account that exists, holds the login name and has
nothing to sign in with.

``rhosocial.user.models.identity.profile.create_account`` /
``create_account_async`` create all three in one transaction.  These tests
prove the commit path, the optional password, and the rollback: a failure after
the anchor leaves no ``users`` and no ``user_infos`` row behind.
"""

from __future__ import annotations

import pytest
import pytest_asyncio

from rhosocial.activerecord.backend.errors import IntegrityError
from rhosocial.activerecord.backend.impl.sqlite.backend import (
    AsyncSQLiteBackend,
    SQLiteBackend,
)
from rhosocial.activerecord.backend.impl.sqlite.config import SQLiteConnectionConfig
from rhosocial.user.models.identity.models import AsyncUser, User
from rhosocial.user.models.identity.password import (
    AsyncPasswordAuth,
    PasswordAuth,
    check_password,
    check_password_async,
)
from rhosocial.user.models.identity.profile import (
    AsyncProfileRecord,
    AsyncUserInfo,
    ProfileRecord,
    UserInfo,
    create_account,
    create_account_async,
    user_info,
    user_info_async,
)
from rhosocial.user.models.impl.postgres.schema import (
    create_all,
    create_all_async,
    drop_all,
    drop_all_async,
)

USERNAME = "alice"
EMAIL = "alice@example.io"


def _sqlite_config() -> SQLiteConnectionConfig:
    return SQLiteConnectionConfig(database=":memory:")


class RefusingCredentials:
    """A credential row whose write fails: the failure *after* the anchor."""

    def __init__(self, **fields) -> None:
        self.fields = fields
        self.id = None

    def save(self) -> None:
        raise RuntimeError("credential write refused")


class RefusingAsyncCredentials(RefusingCredentials):
    """Async twin: the same refusal on the awaited rail."""

    async def save(self) -> None:
        raise RuntimeError("credential write refused")


@pytest.fixture
def account_db():
    """A fresh schema with the three tables an account spans."""
    User.configure(_sqlite_config(), SQLiteBackend)
    backend = User.backend()
    UserInfo.__backend__ = backend
    PasswordAuth.__backend__ = backend
    create_all(backend, sources=[User, UserInfo, PasswordAuth])
    try:
        yield backend
    finally:
        drop_all(backend, sources=[User, UserInfo, PasswordAuth])
        User.__backend__ = None
        UserInfo.__backend__ = None
        PasswordAuth.__backend__ = None


@pytest_asyncio.fixture
async def account_async_db():
    """Asynchronous counterpart of :func:`account_db`."""
    await AsyncUser.configure(_sqlite_config(), AsyncSQLiteBackend)
    backend = AsyncUser.backend()
    AsyncUserInfo.__backend__ = backend
    AsyncPasswordAuth.__backend__ = backend
    await create_all_async(backend, sources=[AsyncUser, AsyncUserInfo, AsyncPasswordAuth])
    try:
        yield backend
    finally:
        await drop_all_async(
            backend, sources=[AsyncUser, AsyncUserInfo, AsyncPasswordAuth]
        )
        AsyncUser.__backend__ = None
        AsyncUserInfo.__backend__ = None
        AsyncPasswordAuth.__backend__ = None


class TestSyncAccountCreation:
    def test_the_account_is_signable_in(self, account_db):
        user = create_account(USERNAME, EMAIL, "pw-one")

        assert user_info(user).username == USERNAME
        credentials = PasswordAuth.query().where(
            PasswordAuth.c.user_id == user.id
        ).all()
        assert len(credentials) == 1
        assert credentials[0].is_active is True
        assert check_password(user, "pw-one") is True
        assert check_password(user, "pw-two") is False

    def test_creation_is_not_a_rotation(self, account_db):
        """Nothing was ever issued, so the session epoch stays where it started."""
        user = create_account(USERNAME, EMAIL, "pw-one")
        assert int(User.find_one(user.id).session_epoch) == 0

    def test_no_password_creates_no_credential_row(self, account_db):
        user = create_account(USERNAME, EMAIL)
        assert user_info(user).username == USERNAME
        assert PasswordAuth.query().count() == 0

    def test_a_duplicate_username_leaves_no_orphan_anchor(self, account_db):
        create_account(USERNAME, EMAIL, "pw-one")
        with pytest.raises(IntegrityError):
            create_account(USERNAME, "other@example.io", "pw-two")

        assert User.query().count() == 1
        assert UserInfo.query().count() == 1
        assert PasswordAuth.query().count() == 1

    def test_a_failure_after_the_anchor_rolls_the_account_back(self, account_db):
        """The write that fails is the last one; nothing before it survives."""
        with pytest.raises(RuntimeError, match="refused"):
            create_account(USERNAME, EMAIL, "pw-one", credential_model=RefusingCredentials)

        assert User.query().count() == 0
        assert UserInfo.query().count() == 0
        assert PasswordAuth.query().count() == 0

    def test_a_custom_profile_model_is_the_one_written(self, account_db):
        user = create_account(USERNAME, EMAIL, "pw-one", model=UserInfo)
        assert ProfileRecord.of(user, UserInfo).email == EMAIL


class TestAsyncAccountCreation:
    async def test_the_account_is_signable_in(self, account_async_db):
        user = await create_account_async(USERNAME, EMAIL, "pw-one")

        assert (await user_info_async(user)).username == USERNAME
        credentials = await AsyncPasswordAuth.query().where(
            AsyncPasswordAuth.c.user_id == user.id
        ).all()
        assert len(credentials) == 1
        assert await check_password_async(user, "pw-one") is True
        assert int((await AsyncUser.find_one(user.id)).session_epoch) == 0

    async def test_no_password_creates_no_credential_row(self, account_async_db):
        await create_account_async(USERNAME, EMAIL)
        assert await AsyncPasswordAuth.query().count() == 0

    async def test_a_failure_after_the_anchor_rolls_the_account_back(
        self, account_async_db
    ):
        with pytest.raises(RuntimeError, match="refused"):
            await create_account_async(
                USERNAME, EMAIL, "pw-one", credential_model=RefusingAsyncCredentials
            )

        assert await AsyncUser.query().count() == 0
        assert await AsyncUserInfo.query().count() == 0
        assert await AsyncPasswordAuth.query().count() == 0

    async def test_a_custom_profile_model_is_the_one_written(self, account_async_db):
        user = await create_account_async(USERNAME, EMAIL, "pw-one")
        assert (await AsyncProfileRecord.of(user, AsyncUserInfo)).email == EMAIL
