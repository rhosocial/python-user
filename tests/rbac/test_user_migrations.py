# tests/rbac/test_user_migrations.py
"""The library's schema as ActiveRecord migration functions, from a user POV."""

import json
import subprocess
import sys

from rhosocial.activerecord.backend.impl.sqlite.backend import SQLiteBackend
from rhosocial.activerecord.backend.impl.sqlite.config import SQLiteConnectionConfig
from rhosocial.activerecord.backend.migration import MigrationDirection
from rhosocial.activerecord.backend.options import ExecutionOptions
from rhosocial.activerecord.backend.schema import StatementType

from rhosocial.user.migrations import (
    SYNC_MIGRATIONS,
    create_audit_tables,
    create_identity_tables,
    create_rbac_tables,
    run_migrations,
    run_migrations_async,
)

EXPECTED_TABLES = {
    "users",
    "user_infos",
    "password_auths",
    "external_identities",
    "roles",
    "permissions",
    "user_roles",
    "role_permissions",
    "groups",
    "user_groups",
    "group_roles",
    "relation_tuples",
    "permission_audits",
    "audit_log",
    "deletion_requests",
    "identity_tombstones",
}


def _sqlite_backend(path=":memory:"):
    backend = SQLiteBackend(SQLiteConnectionConfig(database=str(path)))
    backend.connect()
    return backend


def _sqlite_tables(backend):
    rows = (
        backend.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'",
            options=ExecutionOptions(
                stmt_type=StatementType.SELECT, process_result_set=True
            ),
        ).data
        or []
    )
    return {row["name"] for row in rows if not row["name"].startswith("sqlite_")}


def _table_exists(backend, name: str) -> bool:
    introspector = backend.introspector
    return any(
        introspector.table_exists(candidate)
        for candidate in (name, name.upper(), name.lower())
    )


async def _table_exists_async(backend, name: str) -> bool:
    introspector = backend.introspector
    for candidate in (name, name.upper(), name.lower()):
        if await introspector.table_exists(candidate):
            return True
    return False


def _assert_tables(backend, present: bool):
    for name in EXPECTED_TABLES:
        assert _table_exists(backend, name) is present, name


async def _assert_tables_async(backend, present: bool):
    for name in EXPECTED_TABLES:
        assert await _table_exists_async(backend, name) is present, name


def test_migration_metadata_and_dependencies():
    assert create_identity_tables.__migration__.version == "v001_identity_tables"
    assert create_rbac_tables.__migration__.dependencies == ("v001_identity_tables",)
    assert create_audit_tables.__migration__.dependencies == (
        "v001_identity_tables",
        "v002_rbac_tables",
    )
    assert [f.__migration__.version for f in SYNC_MIGRATIONS] == [
        "v001_identity_tables",
        "v002_rbac_tables",
        "v003_audit_tables",
        "v004_foreign_keys",
    ]


def test_dry_run_renders_every_table_without_creating_any(sync_db):
    result = run_migrations(sync_db, dry_run=True)
    assert result.dry_run is True
    assert result.dry_run_total >= len(EXPECTED_TABLES)
    sql = "\n".join(entry[1] for entry in result.dry_run_sql)
    assert "CREATE TABLE" in sql.upper()
    _assert_tables(sync_db, present=True)


def test_up_then_down_round_trip(core_sync_db):
    run_migrations(core_sync_db, MigrationDirection.DOWN)
    _assert_tables(core_sync_db, present=False)

    run_migrations(core_sync_db)
    _assert_tables(core_sync_db, present=True)


def test_programmatic_group_records_versions(core_sync_db, tmp_path):
    from rhosocial.activerecord.backend.migration import (
        JSONFileMigrationRecordStore,
    )

    store = JSONFileMigrationRecordStore(tmp_path / "programmatic.json")
    run_migrations(core_sync_db, MigrationDirection.DOWN)
    result = run_migrations(core_sync_db, record_store=store)
    assert result.records_written == [
        "v001_identity_tables",
        "v002_rbac_tables",
        "v003_audit_tables",
        "v004_foreign_keys",
    ]
    assert [record.version for record in store.get_applied()] == result.versions

    run_migrations(core_sync_db, MigrationDirection.DOWN, record_store=store)
    assert [record.version for record in store.get_applied()] == []


async def test_async_up_then_down_round_trip(core_async_db):
    await run_migrations_async(core_async_db, MigrationDirection.DOWN)
    await _assert_tables_async(core_async_db, present=False)

    await run_migrations_async(core_async_db)
    await _assert_tables_async(core_async_db, present=True)


async def test_async_dry_run_renders_without_writing(async_db):
    result = await run_migrations_async(async_db, dry_run=True)
    assert result.dry_run is True
    assert result.dry_run_total >= len(EXPECTED_TABLES)
    await _assert_tables_async(async_db, present=True)


async def test_async_group_records_the_sync_fqn(core_async_db, tmp_path):
    from rhosocial.activerecord.backend.migration import (
        JSONFileMigrationRecordStore,
    )

    await run_migrations_async(core_async_db, MigrationDirection.DOWN)
    store = JSONFileMigrationRecordStore(tmp_path / "async.json")
    await run_migrations_async(core_async_db, record_store=store)
    records = store.get_applied()
    assert [r.version for r in records] == [
        "v001_identity_tables",
        "v002_rbac_tables",
        "v003_audit_tables",
        "v004_foreign_keys",
    ]
    assert records[0].migration_fqn == (
        "rhosocial.user.migrations:create_identity_tables"
    )


def test_activerecord_cli_migrate_up_and_down(tmp_path):
    database = tmp_path / "user.db"
    records = tmp_path / "records.json"
    function_fqns = [
        f"rhosocial.user.migrations:{function.__name__}" for function in SYNC_MIGRATIONS
    ]
    common = [
        sys.executable,
        "-m",
        "rhosocial.activerecord.cli",
        "migrate",
        *function_fqns,
        "--backend-class",
        "rhosocial.activerecord.backend.impl.sqlite.backend:SQLiteBackend",
        "--config-class",
        "rhosocial.activerecord.backend.impl.sqlite.config:SQLiteConnectionConfig",
        "--config",
        f"database={database}",
        "--record-store",
        str(records),
    ]

    up = subprocess.run(common, capture_output=True, text=True)
    assert up.returncode == 0, up.stderr
    assert "applied v001_identity_tables" in up.stdout
    assert "applied v003_audit_tables" in up.stdout
    assert "applied v004_foreign_keys" in up.stdout

    backend = _sqlite_backend(database)
    try:
        assert _sqlite_tables(backend) == EXPECTED_TABLES
    finally:
        backend.disconnect()

    saved = json.loads(records.read_text(encoding="utf-8"))
    assert [entry["version"] for entry in saved] == [
        "v001_identity_tables",
        "v002_rbac_tables",
        "v003_audit_tables",
        "v004_foreign_keys",
    ]
    assert all(entry["direction"] == "up" and entry["success"] for entry in saved)

    down = subprocess.run(
        common + ["--direction", "down"], capture_output=True, text=True
    )
    assert down.returncode == 0, down.stderr
    assert "rolled back v003_audit_tables" in down.stdout
    assert "rolled back v004_foreign_keys" in down.stdout

    backend = _sqlite_backend(database)
    try:
        assert _sqlite_tables(backend) == set()
    finally:
        backend.disconnect()
