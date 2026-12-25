# tests/identity/test_profile.py
"""The optional profile module: the human-readable half of the anchor.

``users`` deliberately holds only an id, timestamps and the session epoch.
This module adds the table a standalone deployment needs: a login name, an
address, a display name and the status that disables an account.  The tests
cover the declaration (registered DDL source, unique name/address, status
index), the helpers, and the account-state source that reads the status.
"""

from __future__ import annotations

import pytest
import pytest_asyncio

from rhosocial.activerecord.backend.impl.sqlite.backend import (
    AsyncSQLiteBackend,
    SQLiteBackend,
)
from rhosocial.activerecord.backend.impl.sqlite.config import SQLiteConnectionConfig
from rhosocial.activerecord.backend.named_expression import resolve_named_expression
from rhosocial.user.identity.models import AsyncUser, User
from rhosocial.user.identity.profile import (
    AsyncUserInfo,
    DEFAULT_STATUS,
    TABLE_NAME,
    UserInfo,
    create_user,
    create_user_async,
    find_by_email,
    find_by_username,
    find_by_username_async,
    find_by_email_async,
    update_identity,
    update_identity_async,
    user_info,
    user_info_async,
)
from rhosocial.user.identity.session import (
    ACTIVE_STATUS,
    DISABLED_STATUS,
    AsyncUserAccountSource,
    UserAccountSource,
)
from rhosocial.user.identity.web import LocalLoginSurface
from rhosocial.user.identity.web.seams import LocalProfileUsernameLookup
from rhosocial.user.schema import create_all, create_all_async, drop_all, drop_all_async


def _sqlite_config() -> SQLiteConnectionConfig:
    return SQLiteConnectionConfig(database=":memory:")


@pytest.fixture
def profile_db():
    """A fresh sync schema with ``users`` and ``user_infos`` only."""
    User.configure(_sqlite_config(), SQLiteBackend)
    backend = User.backend()
    UserInfo.__backend__ = backend
    create_all(backend, sources=[User, UserInfo])
    try:
        yield backend
    finally:
        drop_all(backend, sources=[User, UserInfo])
        User.__backend__ = None
        UserInfo.__backend__ = None


@pytest_asyncio.fixture
async def profile_async_db():
    """A fresh async schema with ``users`` and ``user_infos`` only."""
    await AsyncUser.configure(_sqlite_config(), AsyncSQLiteBackend)
    backend = AsyncUser.backend()
    AsyncUserInfo.__backend__ = backend
    await create_all_async(backend, sources=[AsyncUser, AsyncUserInfo])
    try:
        yield backend
    finally:
        await drop_all_async(backend, sources=[AsyncUser, AsyncUserInfo])
        AsyncUser.__backend__ = None
        AsyncUserInfo.__backend__ = None


class TestDeclaration:
    def test_it_is_an_optional_identity_source(self):
        from rhosocial.user.schema import sources_by_domain

        assert TABLE_NAME == "user_infos"
        assert "user_infos" in sources_by_domain()["identity"]

    def test_the_documented_import_path_still_resolves(self):
        from rhosocial.user.identity import AsyncUserInfo as ImportedAsync
        from rhosocial.user.identity import UserInfo as ImportedSync

        assert ImportedSync is UserInfo
        assert ImportedAsync is AsyncUserInfo

    def test_the_identity_migration_group_creates_it(self):
        from rhosocial.user.ddl.migrations import IdentityTables

        assert "user_infos" in IdentityTables().tables()

    def test_the_shape_is_the_documented_one(self):
        assert UserInfo.primary_key() == "user_id"
        assert UserInfo.pk_auto_generated() is False
        assert UserInfo.__foreign_keys__["user_id"] == ("users", "id", "cascade")
        assert {"user_id", "username", "email", "display_name", "status"} <= set(
            UserInfo.model_fields
        )
        assert UserInfo.model_fields["status"].default == DEFAULT_STATUS

    def test_the_named_query_renders_the_declared_shape(self):
        from rhosocial.user.ddl.queries import NamedStatements, create_index

        backend = SQLiteBackend(_sqlite_config())
        sql = resolve_named_expression(
            NamedStatements.CREATE_TABLE, backend.dialect, {"table": TABLE_NAME}
        ).to_sql()[0]
        index_sql = create_index(
            backend.dialect, TABLE_NAME, "idx_user_infos_status"
        ).to_sql()[0]

        assert "user_infos" in sql
        assert "uq_user_infos_username" in sql
        assert "uq_user_infos_email" in sql
        assert "users" in sql  # the foreign key is in the statement
        assert "idx_user_infos_status" in index_sql


class TestSyncHelpers:
    def test_create_lookup_update_and_delete(self, profile_db):
        user = create_user("alice", "alice@example.io", display_name="Alice")
        assert user.id
        assert find_by_username("alice").id == user.id
        assert find_by_email("alice@example.io").id == user.id
        assert user_info(user).display_name == "Alice"

        info = update_identity(user, display_name="Alice Liddell", status="disabled")
        assert info.display_name == "Alice Liddell"
        assert info.status == DISABLED_STATUS

        from rhosocial.user.identity.profile import delete_user

        assert delete_user(user) == 1
        assert User.find_one(user.id) is None
        assert find_by_username("alice") is None

    def test_a_duplicate_username_is_refused_by_the_database(self, profile_db):
        from rhosocial.activerecord.backend.errors import IntegrityError

        create_user("alice", "alice@example.io")
        with pytest.raises(IntegrityError):
            create_user("alice", "other@example.io")

    def test_the_default_status_is_active(self, profile_db):
        user = create_user("alice", "alice@example.io")
        assert user_info(user).status == ACTIVE_STATUS


class TestAccountSourceOutOfTheBox:
    def test_the_profile_status_disables_the_account(self, profile_db):
        user = create_user("alice", "alice@example.io")
        source = UserAccountSource(status_model=UserInfo)
        state = source.load(str(user.id))
        assert state is not None and state.status == ACTIVE_STATUS

        update_identity(user, status=DISABLED_STATUS)
        state = source.load(str(user.id))
        assert state is not None and state.status == DISABLED_STATUS

    def test_a_deleted_profile_reads_as_active(self, profile_db):
        """The anchor says nothing about status; an absent profile is not a ban."""
        UserInfo.query().where(UserInfo.c.user_id == -1).delete_all()
        user = User()
        user.save()
        state = UserAccountSource(status_model=UserInfo).load(str(user.id))
        assert state is not None and state.status == ACTIVE_STATUS


class TestDefaultUsernameLookup:
    async def test_it_queries_the_profile_by_username(self, profile_async_db):
        """The surface's default seam resolves the login name, never the id."""
        user = await create_user_async("alice", "alice@example.io")
        lookup = LocalProfileUsernameLookup()
        found = await lookup.find_user("alice")
        assert found is not None and found.id == user.id
        assert await lookup.find_user(str(user.id)) is None
        assert await lookup.find_user("") is None
        assert await lookup.find_user("ghost") is None

    async def test_the_surface_uses_that_lookup_by_default(self, profile_async_db):
        user = await create_user_async("alice", "alice@example.io")
        surface = LocalLoginSurface(
            passwords=object(),
            accounts=AsyncUserAccountSource(status_model=AsyncUserInfo),
            secret="secret",
            cookie=_cookie(),
            csrf=_csrf(),
            templates="/tmp",
            base_template="base.html",
            locale=_locale(),
        )
        assert isinstance(surface._usernames, LocalProfileUsernameLookup)
        found = await surface._usernames.find_user("alice")
        assert found is not None and found.id == user.id

    async def test_find_by_username_async_reads_the_same_profile(self, profile_async_db):
        user = await create_user_async("alice", "alice@example.io")
        assert (await find_by_username_async("alice")).id == user.id
        assert (await find_by_email_async("alice@example.io")).id == user.id
        assert (await user_info_async(user)).username == "alice"

    async def test_update_identity_async_moves_the_status(self, profile_async_db):
        user = await create_user_async("alice", "alice@example.io")
        info = await update_identity_async(user, status=DISABLED_STATUS)
        assert info.status == DISABLED_STATUS
        state = await AsyncUserAccountSource(status_model=AsyncUserInfo).load(str(user.id))
        assert state is not None and state.status == DISABLED_STATUS


def _cookie():
    from rhosocial.user.identity.web import LocalLoginCookie

    return LocalLoginCookie(
        name="session", secure=False, samesite="lax", path="/", max_age=60
    )


def _csrf():
    from rhosocial.user.identity.web import LocalLoginCsrf

    return LocalLoginCsrf(
        cookie_name="csrf", form_field="csrf", same_site="lax", secure=False
    )


def _locale():
    from rhosocial.user.identity.web import LocalLoginLocale

    return LocalLoginLocale(cookie_name="RHOSOCIAL_LOCALE")
