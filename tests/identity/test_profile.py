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
from rhosocial.user.models.identity.models import AsyncUser, User
from rhosocial.user.models.identity.profile import (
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
    set_profile_status,
    set_profile_status_async,
    update_identity,
    update_identity_async,
    user_info,
    user_info_async,
)
from rhosocial.user.identity.session import (
    ACTIVE_STATUS,
    DISABLED_STATUS,
    AsyncUserAccountSource,
    LocalSessionCodec,
    LocalSessionVerifier,
    NO_PROFILE_STATUS,
    UserAccountSource,
)
from rhosocial.user.identity.web import LocalLoginSurface
from rhosocial.user.identity.web.seams import LocalProfileUsernameLookup
from rhosocial.user.models.impl.postgres.schema import (
    create_all,
    create_all_async,
    drop_all,
    drop_all_async,
)


def _sqlite_config() -> SQLiteConnectionConfig:
    return SQLiteConnectionConfig(database=":memory:")


SECRET = "profile-test-secret"


def _session_cookie(user_id: int, epoch: int) -> str:
    """A standalone session cookie as the verifier would receive it."""
    return LocalSessionCodec.encode(
        subject=str(user_id), session_epoch=epoch, secret=SECRET, ttl_seconds=300
    )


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
        from rhosocial.user.models.impl.postgres.schema import sources_by_domain

        assert TABLE_NAME == "user_infos"
        assert "user_infos" in sources_by_domain()["identity"]

    def test_the_documented_import_path_still_resolves(self):
        from rhosocial.user.identity import AsyncUserInfo as ImportedAsync
        from rhosocial.user.identity import UserInfo as ImportedSync

        assert ImportedSync is UserInfo
        assert ImportedAsync is AsyncUserInfo

    def test_the_identity_migration_group_creates_it(self):
        from rhosocial.user.models.impl.postgres.migration import IdentityTables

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
        from rhosocial.user.models.impl.postgres.schema import NamedStatements, create_index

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

    @pytest.mark.parametrize("model", (UserInfo, AsyncUserInfo))
    def test_the_declared_default_reaches_the_ddl(self, model):
        """A raw insert or a backfill lands where an ORM write does."""
        from rhosocial.user.models.impl.postgres.ddl import ModelDDL

        backend = SQLiteBackend(_sqlite_config())
        sql = ModelDDL(model).create_table(backend.dialect).to_sql()[0]

        assert f"'{DEFAULT_STATUS}' NOT NULL" in sql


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

        from rhosocial.user.models.identity.profile import delete_user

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

    def test_a_raw_insert_without_status_lands_active(self, profile_db):
        """The DDL default, not the ORM, is what a backfill relies on."""
        seed = create_user("seed", "seed@example.io")
        user = User()
        user.save()
        profile_db.execute(
            "INSERT INTO user_infos "
            "(user_id, username, email, created_at, updated_at) "
            "SELECT ?, ?, ?, created_at, updated_at FROM user_infos "
            "WHERE user_id = ?",
            (user.id, "raw", "raw@example.io", seed.id),
        )
        row = UserInfo.find_one(user.id)
        assert row is not None and row.status == ACTIVE_STATUS


class TestAccountSourceOutOfTheBox:
    def test_the_profile_status_disables_the_account(self, profile_db):
        user = create_user("alice", "alice@example.io")
        source = UserAccountSource(status_model=UserInfo)
        state = source.load(str(user.id))
        assert state is not None and state.status == ACTIVE_STATUS

        update_identity(user, status=DISABLED_STATUS)
        state = source.load(str(user.id))
        assert state is not None and state.status == DISABLED_STATUS

    def test_a_missing_profile_is_not_active(self, profile_db):
        """Profiles are required by default: no row means no usable account."""
        user = User()
        user.save()
        source = UserAccountSource(status_model=UserInfo)
        state = source.load(str(user.id))

        assert state is not None
        assert state.status == NO_PROFILE_STATUS
        token = _session_cookie(user.id, epoch=0)
        assert LocalSessionVerifier(SECRET, source).verify(token) is None

    def test_the_opt_out_restores_the_absent_profile_reading(self, profile_db):
        user = User()
        user.save()
        source = UserAccountSource(status_model=UserInfo, require_profile=False)
        state = source.load(str(user.id))

        assert state is not None and state.status == ACTIVE_STATUS
        assert LocalSessionVerifier(SECRET, source).verify(
            _session_cookie(user.id, 0)
        ) is not None

    def test_a_source_that_can_never_see_a_profile_is_refused(self):
        """The default cannot be left implicit when no status model is named."""
        with pytest.raises(ValueError, match="require_profile"):
            UserAccountSource()
        with pytest.raises(ValueError, match="require_profile"):
            AsyncUserAccountSource()

    def test_no_status_model_with_the_opt_out_still_reads_as_active(self, profile_db):
        user = create_user("alice", "alice@example.io")
        source = UserAccountSource(require_profile=False)
        state = source.load(str(user.id))
        assert state is not None and state.status == ACTIVE_STATUS


class TestProfileRequiredAsync:
    async def test_a_missing_profile_is_not_active(self, profile_async_db):
        user = AsyncUser()
        await user.save()
        source = AsyncUserAccountSource(status_model=AsyncUserInfo)
        state = await source.load(str(user.id))

        assert state is not None
        assert state.status == NO_PROFILE_STATUS

    async def test_the_opt_out_restores_the_absent_profile_reading(
        self, profile_async_db
    ):
        user = AsyncUser()
        await user.save()
        source = AsyncUserAccountSource(
            status_model=AsyncUserInfo, require_profile=False
        )
        state = await source.load(str(user.id))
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


class TestStatusIsATransition:
    """A status change is the revocation trigger, not just an attribute write."""

    def test_every_direction_moves_the_epoch(self, profile_db):
        user = create_user("alice", "alice@example.io")
        assert User.find_one(user.id).session_epoch == 0

        assert set_profile_status(user, DISABLED_STATUS).status == DISABLED_STATUS
        assert User.find_one(user.id).session_epoch == 1

        assert set_profile_status(user, ACTIVE_STATUS).status == ACTIVE_STATUS
        assert User.find_one(user.id).session_epoch == 2

    def test_a_redundant_write_moves_nothing(self, profile_db):
        user = create_user("alice", "alice@example.io")
        set_profile_status(user, ACTIVE_STATUS)
        assert User.find_one(user.id).session_epoch == 0

    def test_a_non_status_update_moves_nothing(self, profile_db):
        user = create_user("alice", "alice@example.io")
        update_identity(user, username="alice2", display_name="Alice")
        assert User.find_one(user.id).session_epoch == 0

    def test_update_with_a_status_is_the_same_transition(self, profile_db):
        user = create_user("alice", "alice@example.io")
        update_identity(user, status=DISABLED_STATUS, display_name="Alice")
        assert User.find_one(user.id).session_epoch == 1
        assert user_info(user).status == DISABLED_STATUS

    def test_a_profile_less_user_is_refused(self, profile_db):
        user = User()
        user.save()
        with pytest.raises(ValueError, match="no profile row"):
            set_profile_status(user, DISABLED_STATUS)
        assert User.find_one(user.id).session_epoch == 0


class TestAsyncStatusIsATransition:
    async def test_every_direction_moves_the_epoch(self, profile_async_db):
        user = await create_user_async("alice", "alice@example.io")
        assert (await AsyncUser.find_one(user.id)).session_epoch == 0

        info = await set_profile_status_async(user, DISABLED_STATUS)
        assert info.status == DISABLED_STATUS
        assert (await AsyncUser.find_one(user.id)).session_epoch == 1

        info = await set_profile_status_async(user, ACTIVE_STATUS)
        assert info.status == ACTIVE_STATUS
        assert (await AsyncUser.find_one(user.id)).session_epoch == 2

    async def test_a_non_status_update_moves_nothing(self, profile_async_db):
        user = await create_user_async("alice", "alice@example.io")
        await update_identity_async(user, display_name="Alice")
        assert (await AsyncUser.find_one(user.id)).session_epoch == 0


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
