# tests/identity/test_ddl_schema.py
"""Schema-qualified DDL: name a schema, and every reference follows.

A deployment whose connection points at one schema cannot rely on
``search_path`` for its own tables: ``CREATE TABLE users`` may land elsewhere
and ``REFERENCES "users"`` may bind to a table in another schema.  The named
queries accept ``schema=`` for exactly that, and passing ``None`` (the default)
reproduces the previous statement byte for byte.

The rendering is proved on PostgreSQL's dialect, the only deployment backend:
SQLite deliberately declares no schema namespace and refuses a qualified name.
"""

from __future__ import annotations

import re

import pytest

pytest.importorskip("rhosocial.activerecord.backend.impl.postgres.backend")

from rhosocial.activerecord.backend.impl.postgres.backend import PostgresBackend

from rhosocial.user.models.identity import models as _models  # noqa: F401  (users)
from rhosocial.user.models.identity import password as _password  # noqa: F401
from rhosocial.user.models.identity import profile as _profile  # noqa: F401  (user_infos)
from rhosocial.user.models.impl.postgres.ddl import ModelDDL
from rhosocial.user.models.impl.postgres.schema import (
    NamedStatements,
    create_index,
    create_table,
    drop_table,
)

SCHEMA = "llm"

#: A qualified name as the dialect renders it: the schema part may or may not
#: carry its own quotes, the table part always does.
QUALIFIED_USERS = re.compile(r'(?:"llm"|llm)\."users"')


def _dialect():
    """A dialect instance without a live connection."""
    backend = PostgresBackend(host="localhost", database="ddl", username="u", password="p")
    return backend.dialect


def test_create_table_qualifies_the_table_and_its_references():
    dialect = _dialect()
    sql = create_table(dialect, "password_auths", schema=SCHEMA).to_sql()[0]

    assert sql.startswith('CREATE TABLE "llm"."password_auths"')
    assert re.search(r'REFERENCES\s+(?:"llm"|llm)\."users"', sql)


def test_create_table_of_the_referenced_table_itself():
    """``llm."users"`` is what the reference above binds to."""
    dialect = _dialect()
    sql = create_table(dialect, "users", schema=SCHEMA).to_sql()[0]

    assert sql.startswith("CREATE TABLE ")
    assert QUALIFIED_USERS.search(sql)
    assert '"llm"' in sql


def test_no_schema_leaves_the_statement_unchanged():
    """``schema=None`` is the previous statement, byte for byte."""
    dialect = _dialect()
    model = NamedStatements.source("password_auths")

    previous = ModelDDL(model).create_table(dialect).to_sql()[0]
    explicit_none = create_table(dialect, "password_auths", schema=None).to_sql()[0]
    assert explicit_none == previous
    assert '"llm"' not in explicit_none
    assert explicit_none.startswith('CREATE TABLE "password_auths"')


def test_create_index_qualifies_its_table():
    dialect = _dialect()
    sql = create_index(dialect, "user_infos", "idx_user_infos_status",
                       schema=SCHEMA).to_sql()[0]

    assert sql.startswith('CREATE INDEX')
    assert '"idx_user_infos_status"' in sql
    assert 'ON "llm"."user_infos"' in sql

    plain = create_index(dialect, "user_infos", "idx_user_infos_status").to_sql()[0]
    assert '"llm"' not in plain


def test_create_index_can_ask_for_if_not_exists():
    """The declaration may carry a default; an explicit call can override it."""
    dialect = _dialect()
    declared = create_index(dialect, "user_infos", "idx_user_infos_status").to_sql()[0]
    guarded = create_index(
        dialect, "user_infos", "idx_user_infos_status", if_not_exists=True
    ).to_sql()[0]
    forced_off = create_index(
        dialect, "user_infos", "idx_user_infos_status", if_not_exists=False
    ).to_sql()[0]

    # The model declares this index as idempotent (the sync+async twins share a
    # name, so provisioning both must not fail on the second CREATE INDEX).
    assert declared.startswith('CREATE INDEX IF NOT EXISTS "idx_user_infos_status"')
    assert guarded == declared
    assert "IF NOT EXISTS" not in forced_off
    assert forced_off.startswith('CREATE INDEX "idx_user_infos_status"')

    scoped = create_index(
        dialect, "user_infos", "idx_user_infos_status",
        if_not_exists=True, schema=SCHEMA,
    ).to_sql()[0]
    assert scoped.startswith('CREATE INDEX IF NOT EXISTS "idx_user_infos_status"')
    assert 'ON "llm"."user_infos"' in scoped


def test_drop_table_qualifies_its_table():
    dialect = _dialect()
    assert create_table(dialect, "users", schema=None).to_sql()[0].startswith(
        'CREATE TABLE "users"'
    )
    scoped = drop_table(dialect, "users", schema=SCHEMA).to_sql()[0]
    assert scoped.startswith('DROP TABLE IF EXISTS "llm"."users"')

    plain = drop_table(dialect, "users")
    assert '"llm"' not in plain.to_sql()[0]
