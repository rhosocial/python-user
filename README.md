# rhosocial-user

Identity and RBAC authorization for
[rhosocial-activerecord](https://github.com/rhosocial/python-activerecord):
a `users` table, an optional example profile you can replace, and a
role/permission decision engine. Sync/async symmetric; SQLite / PostgreSQL /
MySQL / MariaDB supported (Firebird best-effort).

## Features

- **Minimal identity** — `users` carries `id` + timestamps only; attributes
  live in a 1:1 profile table.
- **Example profile (`user_infos`)** — username / email / display name /
  status with `UNIQUE(username)` and `UNIQUE(email)`; a reference
  implementation you may copy or replace.
- **RBAC decision engine** — `checker.can(user, action, resource)` with
  deny-precedence and instance-level overrides (RBAC2).
- **Group inheritance** (RBAC1, optional) — roles propagate along the group
  tree via a `parent_id` ancestor walk.
- **ABAC conditions** — attribute rules on permissions
  (`dept == eng and level > 5`), recursive-descent parser (no `eval`),
  fail-closed.
- **ReBAC relation tuples** (optional) — Zanzibar-style direct relations
  (`doc:42#viewer@user:7`) complementing role checks.
- **Policy export/import** — Casbin-shaped JSON (`export_policy()` /
  `import_policy()`).
- **N+1 prevention** — decision path uses eager loading (`with_()`) and
  IN-filtered queries.
- **Decision TTL cache** — warm-path `can()` is 0 queries, ~1µs.
- **Audit trail** (optional) — decision hook + `permission_audits`, and an
  entity-change log (`audit_log`) fed by the event bus.
- **FastAPI integration** (optional) — `require_permission()` dependency.
- **CLI** — `rar-user` for init / user / role / permission / check / matrix.
- **Cross-backend** — SQLite, PostgreSQL, MySQL 8.0+, MariaDB 10.6+
  (Firebird best-effort). Analytical engines (ClickHouse / BigQuery /
  Snowflake) and Oracle / SQL Server are out of scope.

## Quick start

```python
from rhosocial.user.identity import User
from rhosocial.user.identity.profile import create_user, find_by_username
from rhosocial.user.rbac import (
    Role, Permission, UserRole, RolePermission, PermissionChecker,
)

from rhosocial.activerecord.backend.impl.sqlite.backend import SQLiteBackend
from rhosocial.activerecord.backend.impl.sqlite.config import SQLiteConnectionConfig
from rhosocial.user.migrations import run_migrations

cfg = SQLiteConnectionConfig(database="app.db")
User.configure(cfg, SQLiteBackend)
backend = User.backend()
run_migrations(backend)                 # the library's full schema

# Seed
admin = Role(name="admin"); admin.save()
read_doc = Permission(name="read_doc", resource="doc", action="read")
read_doc.save()
RolePermission(role_id=admin.id, permission_id=read_doc.id).save()

alice = create_user("alice", "alice@acme.io")
UserRole(user_id=alice.id, role_id=admin.id).save()

# Decide
checker = PermissionChecker()
checker.can(alice, "read", "doc")       # True
checker.can(alice, "write", "doc")      # False
```

### FastAPI

```python
from rhosocial.user.rbac.fastapi import require_permission

@app.get("/docs/{doc_id}")
def read_doc(doc_id: str, _=Depends(require_permission("read", "doc"))):
    ...
```

### CLI

Two-level commands with an FQN-based backend/connection contract
(`--backend/--connection` flags, or `USER_BACKEND` / `USER_CONNECTION`
env vars):

```bash
export USER_CONNECTION=myapp.connections.prod_db
rar-user schema show                      # preflight: registered tables
rar-user init --skip-existing             # idempotent table creation

# Versioned schema process through the ActiveRecord CLI
rhosocial-activerecord migrate \
  rhosocial.user.migrations:create_identity_tables \
  rhosocial.user.migrations:create_rbac_tables \
  rhosocial.user.migrations:create_audit_tables \
  --backend-class rhosocial.activerecord.backend.impl.sqlite.backend:SQLiteBackend \
  --config-class rhosocial.activerecord.backend.impl.sqlite.config:SQLiteConnectionConfig \
  --config database=app.db --record-store user-migrations.json
rar-user user create --username alice --email a@x.io --password secret
rar-user role create --name admin
rar-user role assign --user 1 --role 1
rar-user permission grant --role 1 --resource doc --action read
rar-user check --user 1 --action read --resource doc --explain
```

Migration CLI output and exit codes:

- normal results go to stdout; failures go to stderr;
- `0` success, `2` usage / bad FQN, `4` backend unavailable,
  `7` migration state (dependency, already/not applied, version conflict),
  `8` migration function raised;
- `--dry-run` prints `-- <version> <statement>: <SQL>` without writing;
- `--list` shows versions and dependencies, `--plan` shows the order for the
  selected direction;
- `--output json` emits one JSON object on stdout for success, dry-run,
  list/plan, and errors (errors still use the same nonzero exit code).
- A sync migration may declare `async_variant="module:function"`; `--async`
  and `run_migrations_async` select the async function while keeping the sync
  FQN as the recorded version identity.

## Optional modules (adopt-by-import)

Nothing below registers a table until you import it:

```python
from rhosocial.user.identity import profile     # user_infos + helpers
from rhosocial.user.identity import password    # password_auths
from rhosocial.user.identity import federation  # external_identities
from rhosocial.user.rbac import groups          # groups / user_groups / group_roles
from rhosocial.user.rbac import rebac           # relation_tuples
from rhosocial.user.rbac import audits          # permission_audits
from rhosocial.user import audit                # audit_log + event writer
```

`run_migrations()` (and the CLI entry below) targets the library's full
schema, so it imports these optional modules itself. For a custom subset,
build the statements yourself or keep using
`rhosocial.user.schema.create_all(backend, sources=[...])`.

## Replacing the example profile table

`user_infos` is a reference implementation, not a requirement. Define your
own 1:1 model with a `user_id` primary key and pass it to the helpers:

```python
from rhosocial.user.identity.profile import find_by_username

class AppUserInfo(DefaultTimestampMixin, ActiveRecord):
    @classmethod
    def table_name(cls): return "app_user_infos"
    @classmethod
    def primary_key(cls): return "user_id"
    @classmethod
    def pk_auto_generated(cls): return False

    user_id: int
    username: str
    email: str
    phone: str

find_by_username("alice", model=AppUserInfo)
```

Customize a table by declaring the columns on your own model
(`UseSqlType` / `UseConstraint` / `UseIndex` / `UseComment`) and passing it as
a source: `create_all(backend, sources=[AppUserInfo, ...])`. Keep `UNIQUE` on
the identifier columns — the database is the only place that prevents two
concurrent inserts from taking the same username or email.

## Architecture notes

- `rhosocial.user` is an **open namespace directory** (PEP 420): each
  capability module is imported directly; there is no facade module.
- **identity** is the user row; the example profile and credentials are
  optional modules.
- Cross-module relations are opt-in factories (`rhosocial.user.links`);
  base entities ship relation-free.
- Schema creation is source-based: importing a capability module registers
  its model. `base.derivation` turns that declaration into statements;
  `create_all()` executes the registered set, and
  `rhosocial.user.migrations` layers versions, dependencies and a group
  transaction on top.
- Models declare **facts, not SQL**: every model module carries its field
  annotations next to the fields; there is no separate per-domain schema
  module and no per-model DDL builder.

## Module guides

| Module | Guide | Owns |
|---|---|---|
| `identity` | [`src/rhosocial/user/identity/README.md`](src/rhosocial/user/identity/README.md) | `User`, example profile, credentials, federated links |
| `rbac` | [`src/rhosocial/user/rbac/README.md`](src/rhosocial/user/rbac/README.md) | roles, permissions, decision engine, groups, tuples |

## Test matrix

CI runs the suite against shared development servers: MySQL 9.7 / 9.4,
MariaDB 13.0 / 12.3, PostgreSQL 18 / 17 and Firebird 6 / 5, two scenarios per
backend. Connection profiles are **local-only**: `tests/config/` is gitignored
here and in the backend repositories. CI does not need them: GitHub Actions
service containers provide the databases, and each job writes its own scenario
YAML (127.0.0.1, throwaway credentials) into `tests/config/` before running —
the same pattern the `python-activerecord` backend repositories use.
SQLite in-memory is the local default.

Local usage:

```bash
cp tests/config.example.yaml tests/config/mysql_scenarios.yaml   # fill real values
USER_TEST_BACKEND=rhosocial.activerecord.backend.impl.mysql \
USER_TEST_CONNECTION=connections.mysql_local \
PYTHONPATH=src:tests python -m pytest tests/rbac -q
```

Firebird needs the native client library installed (`fbclient.dll` on Windows);
it is part of the tested five-backend matrix (SQLite, PostgreSQL, MySQL,
MariaDB, Firebird), not best-effort. Oracle, SQL Server and analytical engines
remain out of scope.

## Documentation

- [English documentation](docs/en_US/README.md)
- [中文文档](docs/zh_CN/README.md)

## License

Apache-2.0
