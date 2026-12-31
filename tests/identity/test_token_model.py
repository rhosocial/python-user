# tests/identity/test_token_model.py
"""The token row class is injectable; the shipped model stays the default.

``local_tokens`` is this library's table, but a deployment may keep its tokens
in its own model with the same column surface.  The issuers and verifiers then
must be able to read *that* class instead of a copy of the verification
logic — ``token_model=`` is the seam, on both rails.  Passing nothing keeps
:class:`LocalToken` / :class:`AsyncLocalToken`, and the returned values are
identical either way.
"""

from __future__ import annotations

from typing import ClassVar

import pytest
import pytest_asyncio

from rhosocial.activerecord.backend.impl.sqlite.backend import (
    AsyncSQLiteBackend,
    SQLiteBackend,
)
from rhosocial.activerecord.backend.impl.sqlite.config import SQLiteConnectionConfig
from rhosocial.user.models.identity.models import AsyncUser, User
from rhosocial.user.models.identity.profile import AsyncUserInfo, UserInfo
from rhosocial.user.identity.session import AsyncUserAccountSource, UserAccountSource
from rhosocial.user.models.identity.token import (
    AsyncLocalToken,
    AsyncLocalTokenIssuer,
    AsyncLocalTokenVerifier,
    LocalToken,
    LocalTokenDigest,
    LocalTokenIssuer,
    LocalTokenVerifier,
)
from rhosocial.user.models.impl.postgres.schema import (
    create_all,
    create_all_async,
    drop_all,
    drop_all_async,
)

USERNAME = "alice"
EMAIL = "alice@example.io"
CAPABILITY = "user.self:read"


def _sqlite_config() -> SQLiteConnectionConfig:
    return SQLiteConnectionConfig(database=":memory:")


class CountingToken(LocalToken):
    """A substitute row class: the same table, with its use counted."""

    query_calls: ClassVar[int] = 0
    save_calls: ClassVar[int] = 0

    @classmethod
    def table_name(cls):
        return "local_tokens"

    @classmethod
    def query(cls, *args, **kwargs):
        CountingToken.query_calls += 1
        return super().query(*args, **kwargs)

    def save(self, *args, **kwargs):
        CountingToken.save_calls += 1
        return super().save(*args, **kwargs)


class AsyncCountingToken(AsyncLocalToken):
    """Async twin of :class:`CountingToken`."""

    query_calls: ClassVar[int] = 0
    save_calls: ClassVar[int] = 0

    @classmethod
    def table_name(cls):
        return "local_tokens"

    @classmethod
    def query(cls, *args, **kwargs):
        AsyncCountingToken.query_calls += 1
        return super().query(*args, **kwargs)

    async def save(self, *args, **kwargs):
        AsyncCountingToken.save_calls += 1
        return await super().save(*args, **kwargs)


@pytest.fixture(autouse=True)
def _reset_counters():
    CountingToken.query_calls = CountingToken.save_calls = 0
    AsyncCountingToken.query_calls = AsyncCountingToken.save_calls = 0


@pytest.fixture
def token_db():
    User.configure(_sqlite_config(), SQLiteBackend)
    backend = User.backend()
    UserInfo.__backend__ = backend
    LocalToken.__backend__ = backend
    create_all(backend, sources=[User, UserInfo, LocalToken])
    try:
        yield backend
    finally:
        drop_all(backend, sources=[User, UserInfo, LocalToken])
        User.__backend__ = None
        UserInfo.__backend__ = None
        LocalToken.__backend__ = None


@pytest_asyncio.fixture
async def token_async_db():
    await AsyncUser.configure(_sqlite_config(), AsyncSQLiteBackend)
    backend = AsyncUser.backend()
    AsyncUserInfo.__backend__ = backend
    AsyncLocalToken.__backend__ = backend
    await create_all_async(backend, sources=[AsyncUser, AsyncUserInfo, AsyncLocalToken])
    try:
        yield backend
    finally:
        await drop_all_async(backend, sources=[AsyncUser, AsyncUserInfo, AsyncLocalToken])
        AsyncUser.__backend__ = None
        AsyncUserInfo.__backend__ = None
        AsyncLocalToken.__backend__ = None


def _account() -> User:
    user = User()
    user.save()
    UserInfo(user_id=user.id, username=USERNAME, email=EMAIL).save()
    return user


class TestTheDefaultIsTheShippedModel:
    def test_the_verifier_reads_the_shipped_model_by_default(self):
        verifier = LocalTokenVerifier(UserAccountSource(status_model=UserInfo))
        assert verifier.token_model is LocalToken

    def test_the_async_verifier_reads_its_shipped_model_by_default(self):
        verifier = AsyncLocalTokenVerifier(
            AsyncUserAccountSource(status_model=AsyncUserInfo)
        )
        assert verifier.token_model is AsyncLocalToken

    def test_the_default_output_is_the_previous_one(self, token_db):
        user = _account()
        issued = LocalTokenIssuer.issue(user.id, [CAPABILITY])
        verifier = LocalTokenVerifier(UserAccountSource(status_model=UserInfo))

        principal = verifier.verify(issued.token)
        assert principal is not None
        assert principal.subject == str(user.id)
        assert principal.scopes == frozenset({CAPABILITY})
        assert principal.token_id == str(issued.token_id)
        assert verifier.verify_token(issued.token).scopes == [CAPABILITY]


class TestInjectedModelIsTheOneUsed:
    def test_a_substitute_model_is_what_the_verifier_queries(self, token_db):
        user = _account()
        issued = LocalTokenIssuer.issue(user.id, [CAPABILITY])
        accounts = UserAccountSource(status_model=UserInfo)

        injected = LocalTokenVerifier(accounts, token_model=CountingToken)
        assert injected.token_model is CountingToken
        principal = injected.verify(issued.token)

        assert CountingToken.query_calls >= 1
        assert principal == LocalTokenVerifier(accounts).verify(issued.token)
        assert injected.verify_token(issued.token).subject == str(user.id)

    def test_a_substitute_model_is_what_the_issuer_writes(self, token_db):
        user = _account()
        issued = LocalTokenIssuer.issue(
            user.id, [CAPABILITY], token_model=CountingToken
        )

        assert CountingToken.save_calls == 1
        row = LocalToken.find_one(issued.token_id)
        assert row is not None
        assert row.token_hash == LocalTokenDigest.of(issued.token)

    def test_a_substitute_model_is_what_the_issuer_revokes(self, token_db):
        user = _account()
        issued = LocalTokenIssuer.issue(
            user.id, [CAPABILITY], token_model=CountingToken
        )
        assert LocalTokenIssuer.revoke(
            issued.token_id, token_model=CountingToken
        ) == 1

        assert CountingToken.query_calls >= 1
        assert LocalToken.find_one(issued.token_id).revoked_at is not None
        assert LocalTokenVerifier(
            UserAccountSource(status_model=UserInfo)
        ).verify(issued.token) is None


class TestAsyncTwinOfTheSeam:
    async def test_a_substitute_model_is_what_the_verifier_queries(self, token_async_db):
        user = AsyncUser()
        await user.save()
        await AsyncUserInfo(user_id=user.id, username=USERNAME, email=EMAIL).save()
        issued = await AsyncLocalTokenIssuer.issue(user.id, [CAPABILITY])
        accounts = AsyncUserAccountSource(status_model=AsyncUserInfo)

        injected = AsyncLocalTokenVerifier(accounts, token_model=AsyncCountingToken)
        assert injected.token_model is AsyncCountingToken
        principal = await injected.verify(issued.token)

        assert AsyncCountingToken.query_calls >= 1
        assert principal == await AsyncLocalTokenVerifier(accounts).verify(issued.token)

    async def test_a_substitute_model_is_what_the_issuer_writes_and_revokes(
        self, token_async_db
    ):
        user = AsyncUser()
        await user.save()
        await AsyncUserInfo(user_id=user.id, username=USERNAME, email=EMAIL).save()
        issued = await AsyncLocalTokenIssuer.issue(
            user.id, [CAPABILITY], token_model=AsyncCountingToken
        )

        assert AsyncCountingToken.save_calls == 1
        assert await AsyncLocalTokenIssuer.revoke(
            issued.token_id, token_model=AsyncCountingToken
        ) == 1
        assert await AsyncLocalToken.find_one(issued.token_id) is not None
