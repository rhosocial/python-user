# tests/identity/test_schema_application.py
"""DDL application: the two rails are not interchangeable, and a schema is a step.

A backend belongs to one rail.  Calling the synchronous entry point with
an asynchronous backend does not fail loudly on its own — it builds a coroutine
nobody awaits, so nothing is written and only a ``RuntimeWarning`` says so.
:class:`rhosocial.user.models.impl.postgres.schema.StatementPlan` therefore refuses the wrong rail
up front, and the asynchronous entry point refuses a synchronous backend the
same way.

Provisioning into a named schema has two halves that used to be one hand-written
step in each application: the ``CREATE SCHEMA IF NOT EXISTS`` namespace and the
tables qualified with it.  ``rhosocial.user.models.impl.postgres.schema.create_schema`` is the
first half's single definition (here, once), and ``create_all(..., schema=…)``
applies both; a dialect without a schema namespace refuses rather than
rendering a statement the engine cannot run.
"""

from __future__ import annotations

import warnings

import pytest

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.impl.sqlite.backend import (
    AsyncSQLiteBackend,
    SQLiteBackend,
)
from rhosocial.activerecord.backend.impl.sqlite.config import SQLiteConnectionConfig
from rhosocial.activerecord.backend.options import ExecutionOptions
from rhosocial.activerecord.backend.schema import StatementType
from rhosocial.user.models.impl.postgres.migration import IdentityTables
from rhosocial.user.models.impl.postgres.schema import NamedStatements
from rhosocial.user.models.impl.postgres.schema import create_schema as create_schema_query
from rhosocial.user.models.identity.models import AsyncUser, User
from rhosocial.user.models.identity.profile import AsyncUserInfo, UserInfo
from rhosocial.user.models.impl.postgres.schema import (
    BackendTrack,
    BackendTrackError,
    StatementPlan,
    create_all,
    create_all_async,
    create_namespace,
    create_namespace_async,
    create_statements,
    drop_all,
    drop_all_async,
)

SCHEMA = "app"


def _sqlite_config() -> SQLiteConnectionConfig:
    return SQLiteConnectionConfig(database=":memory:")


def _tables(backend: SQLiteBackend) -> list:
    """The user-visible table names present in the SQLite database."""
    options = ExecutionOptions(stmt_type=StatementType.DQL)
    result = backend.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'",
        (),
        options=options,
    )
    names = []
    for row in result.data or ():
        name = row["name"] if isinstance(row, dict) else row[0]
        if not str(name).startswith("sqlite_"):  # SQLite's own bookkeeping
            names.append(name)
    return names


def _postgres_backend():
    """An unconnected PostgreSQL backend: its dialect renders, nothing runs."""
    pytest.importorskip("rhosocial.activerecord.backend.impl.postgres.backend")
    from rhosocial.activerecord.backend.impl.postgres.backend import PostgresBackend

    return PostgresBackend(host="localhost", database="ddl", username="u", password="p")


class TestRails:
    """Each backend has one rail; the wrong entry point refuses, loudly."""

    def test_the_two_rails_are_told_apart(self):
        assert BackendTrack.of(AsyncSQLiteBackend(_sqlite_config())) == BackendTrack.ASYNC
        assert BackendTrack.of(SQLiteBackend(_sqlite_config())) == BackendTrack.SYNC

    def test_a_sync_create_all_on_an_async_backend_is_refused(self):
        """The failure names the async entry point and creates no coroutine."""
        backend = AsyncSQLiteBackend(_sqlite_config())
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            with pytest.raises(BackendTrackError) as raised:
                create_all(backend, sources=[User])

        assert "create_all_async" in str(raised.value)
        assert not [
            record for record in caught if issubclass(record.category, RuntimeWarning)
        ]

    def test_a_sync_drop_all_on_an_async_backend_is_refused(self):
        backend = AsyncSQLiteBackend(_sqlite_config())
        with pytest.raises(BackendTrackError):
            drop_all(backend, sources=[User])

    def test_the_plan_refuses_an_async_backend_even_with_no_statements(self):
        backend = AsyncSQLiteBackend(_sqlite_config())
        with pytest.raises(BackendTrackError, match="apply_async"):
            StatementPlan(backend).apply([])

    async def test_the_async_plan_refuses_a_sync_backend(self):
        backend = SQLiteBackend(_sqlite_config())
        with pytest.raises(BackendTrackError, match="apply"):
            await StatementPlan(backend).apply_async([])

    def test_the_sync_entry_point_still_works_on_a_sync_backend(self):
        backend = SQLiteBackend(_sqlite_config())
        User.__backend__ = backend
        UserInfo.__backend__ = backend
        try:
            report = create_all(backend, sources=[User, UserInfo])
            assert report["created"] == ["users", "user_infos"]
            assert set(_tables(backend)) == {"users", "user_infos"}
        finally:
            drop_all(backend, sources=[User, UserInfo])
            User.__backend__ = None
            UserInfo.__backend__ = None

    async def test_the_async_entry_point_really_creates_the_tables(self):
        """The awaited path writes: a row can be saved into the new table."""
        await AsyncUser.configure(_sqlite_config(), AsyncSQLiteBackend)
        backend = AsyncUser.backend()
        AsyncUserInfo.__backend__ = backend
        try:
            report = await create_all_async(backend, sources=[AsyncUser, AsyncUserInfo])
            assert report["created"] == ["users", "user_infos"]

            user = AsyncUser()
            await user.save()
            assert await AsyncUser.find_one(user.id) is not None
        finally:
            await drop_all_async(backend, sources=[AsyncUser, AsyncUserInfo])
            AsyncUser.__backend__ = None
            AsyncUserInfo.__backend__ = None


class TestSchemaNamespace:
    """``CREATE SCHEMA IF NOT EXISTS`` is a named query, not a literal."""

    def test_the_named_query_renders_the_statement(self):
        dialect = _postgres_backend().dialect
        sql = create_schema_query(dialect, SCHEMA).to_sql()[0]
        assert sql == f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'

    def test_it_can_be_asked_for_without_the_guard(self):
        dialect = _postgres_backend().dialect
        sql = create_schema_query(dialect, SCHEMA, if_not_exists=False).to_sql()[0]
        assert sql == f'CREATE SCHEMA "{SCHEMA}"'

    def test_a_dialect_without_schemas_refuses_the_query(self):
        from rhosocial.activerecord.backend.impl.sqlite.backend import SQLiteBackend

        backend = SQLiteBackend(_sqlite_config())
        with pytest.raises(UnsupportedFeatureError, match="CREATE SCHEMA") as raised:
            create_schema_query(backend.dialect, SCHEMA)
        assert "schema namespace" in str(raised.value)

    def test_the_executor_refuses_a_schemaless_backend(self):
        backend = SQLiteBackend(_sqlite_config())
        with pytest.raises(UnsupportedFeatureError, match="CREATE SCHEMA"):
            create_namespace(backend, SCHEMA)
        assert _tables(backend) == []

    async def test_the_async_executor_refuses_a_schemaless_backend(self):
        backend = AsyncSQLiteBackend(_sqlite_config())
        with pytest.raises(UnsupportedFeatureError, match="CREATE SCHEMA"):
            await create_namespace_async(backend, SCHEMA)

    def test_the_create_hook_emits_the_namespace_first(self):
        """``create_statements`` is what ``create_all`` executes, in order."""
        backend = _postgres_backend()
        statements = create_statements(backend, sources=[UserInfo], schema=SCHEMA)

        assert statements[0].to_sql()[0] == f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'
        assert statements[1].to_sql()[0].startswith(f'CREATE TABLE "{SCHEMA}"."user_infos"')
        assert all(f'"{SCHEMA}"' in statement.to_sql()[0] for statement in statements)

    def test_without_a_schema_the_statements_are_unchanged(self):
        backend = _postgres_backend()
        statements = create_statements(backend, sources=[UserInfo])
        qualified = f'"{SCHEMA}"'
        assert all(qualified not in statement.to_sql()[0] for statement in statements)
        assert statements[0].to_sql()[0].startswith('CREATE TABLE "user_infos"')

    def test_create_all_refuses_a_schema_on_a_schemaless_backend(self):
        backend = SQLiteBackend(_sqlite_config())
        with pytest.raises(UnsupportedFeatureError, match="CREATE SCHEMA"):
            create_all(backend, sources=[User], schema=SCHEMA)
        assert _tables(backend) == []

    async def test_the_async_hook_refuses_a_schema_on_a_schemaless_backend(self):
        """The refusal happens before the namespace, and the database is intact."""
        await AsyncUser.configure(_sqlite_config(), AsyncSQLiteBackend)
        backend = AsyncUser.backend()
        AsyncUserInfo.__backend__ = backend
        try:
            with pytest.raises(UnsupportedFeatureError, match="CREATE SCHEMA"):
                await create_all_async(backend, sources=[AsyncUser], schema=SCHEMA)

            report = await create_all_async(backend, sources=[AsyncUser])
            assert report["created"] == ["users"]
        finally:
            await drop_all_async(backend, sources=[AsyncUser])
            AsyncUser.__backend__ = None
            AsyncUserInfo.__backend__ = None


class _RecordingContext:
    """A migration context stand-in: records the named queries, runs nothing."""

    def __init__(self) -> None:
        self.dialect = SQLiteBackend(_sqlite_config()).dialect
        self.calls = []

    def execute(self, qualified_name, params=None, **kwargs):
        self.calls.append((qualified_name, dict(params or {})))
        return {}


class _IdentityInSchema(IdentityTables):
    """The identity group, provisioned into a named schema."""

    schema = SCHEMA


class TestMigrationHook:
    """A named migration that names a schema creates the namespace first."""

    def test_the_namespace_is_the_first_step(self):
        context = _RecordingContext()
        _IdentityInSchema().up(context)

        assert context.calls[0] == (NamedStatements.CREATE_SCHEMA, {"schema": SCHEMA})
        assert all(call[1].get("schema") == SCHEMA for call in context.calls[1:])

    def test_an_unqualified_migration_emits_no_schema_statement(self):
        context = _RecordingContext()
        IdentityTables().up(context)

        assert all(
            name != NamedStatements.CREATE_SCHEMA for name, _ in context.calls
        )
