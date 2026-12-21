# rhosocial-user

Identity and RBAC authorization for
[rhosocial-activerecord](https://github.com/rhosocial/python-activerecord):
a `users` table and a role/permission decision engine. The framework owns the
identity anchor and the authorization primitives; concrete profile and
preference tables belong to the application. One distribution,
`rhosocial-user`, ships the framework plus a self-contained local identity
system (`rhosocial.user.app.local`), with the Keycloak-backed shell kept in the
repository as `rhosocial.user.app.agentplane`. Sync/async symmetric;
PostgreSQL is the only supported backend.

## Features

- **Minimal identity** — `users` carries `id` + timestamps only; attributes
  live in application-owned tables keyed by `user_id`.
- **Bundled local identity app (`rhosocial.user.app.local`)** — password
  sign-in, durable server-side sessions, personal access tokens, step-up,
  account self-service, preferences and contacts, plus admin pages and the
  `rar-user` CLI. It imports only public `rhosocial.user` APIs and never the
  agentplane framework; its web stack is the optional `[local]` extra.
- **RBAC decision engine** — `checker.can(user, action, resource)` with
  deny-precedence and instance-level overrides (RBAC2).
- **Default policy** — a seedable preset (`super_admin`, `identity_admin`,
  `group_admin`, `auditor`, `user`) whose permissions are scope-shaped
  (`user.users:read`). `rar-user init` seeds it idempotently, creating no users
  or groups; `--no-seed` leaves the definitions empty.
- **Sample organisation** — `rar-user sample seed` creates a small but complete
  demo: a super administrator, scoped domain administrators (role + relation
  tuple), ordinary users, nested groups and an auditor. Idempotent and opt-in.
- **Local contact data** — verified phone numbers, masked national ID and
  address, plus registered WeChat / Google / Facebook / Microsoft / GitHub
  handles. Social handles are labels for future binding, never login links.
- **Web sign-in** — password login against the local `password_auths` table,
  an HttpOnly opaque session cookie (only its SHA-256 digest is stored), CSRF
  double-submit, revocable sessions and access tokens, login throttling and a
  generic failure message. Served by
  `uvicorn rhosocial.user.app.local.web:from_environment --factory`.
  The agentplane shell (`rhosocial.user.app.agentplane`) keeps the Keycloak
  authorization-code + PKCE flow for deployments built on that framework.
- **Management pages** — server-rendered users, groups, roles and audits under
  `/admin`, guarded by the local RBAC graph (`user.users:read`,
  `user.groups:read`, `user.roles:read`, `user.audits:read`); role assignment is
  a CSRF-protected POST (`user.roles:write`).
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
- **Backend** — PostgreSQL only. Other engines are out of scope; the ORM's
  expression layer keeps the code free of hand-written SQL.

## Quick start

```python
from rhosocial.user.identity import User
from rhosocial.user.app.local.profile import create_user, find_by_username
from rhosocial.user.rbac import (
    Role, Permission, UserRole, RolePermission, PermissionChecker,
)

from rhosocial.activerecord.backend.impl.postgres.backend import PostgresBackend
from rhosocial.activerecord.backend.impl.postgres.config import (
    PostgresConnectionConfig,
)
from rhosocial.user.migrations import run_migrations

cfg = PostgresConnectionConfig(
    host="localhost", port=5432, database="app",
    username="app", password="<password>", sslmode="prefer",
)
User.configure(cfg, PostgresBackend)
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
rar-user init --skip-existing             # idempotent tables + preset RBAC seed
rar-user sample seed                      # optional demo organisation (users, groups)

# Versioned schema process through the ActiveRecord CLI
rhosocial-activerecord migrate \
  rhosocial.user.migrations:create_identity_tables \
  rhosocial.user.migrations:create_rbac_tables \
  rhosocial.user.migrations:create_audit_tables \
  rhosocial.user.app.local.migrations:create_local_app_tables \
  rhosocial.user.app.local.migrations:add_local_app_foreign_keys \
  --connection myapp.connections.prod_db \
  --record-store user-migrations.json
rar-user user create --username alice --email a@x.io --password secret
rar-user role create --name admin
rar-user role assign --user 1 --role 1
rar-user permission grant --role 1 --resource doc --action read
rar-user check --user 1 --action read --resource doc --explain
```

### Local development (plain HTTP)

The local identity system needs no external provider. Point it at a database,
create the schema and the first administrator, then start the web shell:

```bash
export USER_SQLITE_PATH=./user_dev.db          # or USER_CONNECTION / USER_DB_*
export USER_SESSION_SECURE=false               # plain HTTP locally
rar-user init --skip-existing \
    --admin-username admin --admin-email admin@example.io \
    --admin-password '<a long password>'
uvicorn rhosocial.user.app.local.web:from_environment --factory \
    --host 0.0.0.0 --port 8081
```

`USER_SESSION_SECURE` must stay `true` behind TLS; `false` is only for the
local HTTP run. `USER_IDENTITY_SYSTEM` is fixed at deployment time and must
name a built-in or installed identity system (`local` or `agentplane` here);
this application only runs the `local` one. Other useful variables:
`USER_SESSION_TTL_SECONDS`, `USER_PASSWORD_MIN_LENGTH`,
`USER_LOGIN_MAX_FAILURES`, `USER_STEP_UP_TTL_SECONDS`, `USER_LOCALE_MODE` and
`USER_LOCALE`.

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
from rhosocial.user.identity import password    # password_auths
from rhosocial.user.identity import federation  # external_identities
from rhosocial.user.rbac import groups          # groups / user_groups / group_roles
from rhosocial.user.rbac import rebac           # relation_tuples
from rhosocial.user.rbac import audits          # permission_audits
from rhosocial.user import audit                # audit_log + event writer
```

The bundled local application adds its own tables on top:

```python
from rhosocial.user.app.local import profile          # user_infos + helpers
```

`run_migrations()` (and the CLI entry below) targets the framework's full
schema, so it imports these optional modules itself. Application tables have
their own migration group in `rhosocial.user.app.local.migrations`, which also
runs the framework group first. For a custom subset, build the statements
yourself or keep using `rhosocial.user.schema.create_all(backend, sources=[...])`.

## Replacing the example profile table

`user_infos` is the bundled local application's table, not part of the
framework. Define your own model with a `user_id` primary key and pass it to
the helpers:

```python
from rhosocial.user.app.local.profile import find_by_username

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

PostgreSQL is the only backend CI tests: one job runs the suite against
PostgreSQL 18 on Python 3.15, started as a GitHub Actions service container.
Connection profiles are **local-only**: `tests/config/` is gitignored here and
in the backend repositories. CI does not need them: the job writes its own
scenario YAML (127.0.0.1, throwaway credentials) into `tests/config/` before
running — the same pattern the `python-activerecord` backend repositories use.

The `tests/rbac` suite also runs unchanged on SQLite in memory, which is the
zero-configuration default for pure-logic tests. SQLite is a test fixture
here, not a supported deployment backend.

The bundled local application has its own suite in `tests/user_app`: it uses a
temporary SQLite file by default and the configured scenario when
`USER_TEST_BACKEND` / `USER_TEST_CONNECTION` are set.

Local usage:

```bash
cp tests/config.example.yaml tests/config/postgres_scenarios.yaml  # fill real values
USER_TEST_BACKEND=rhosocial.activerecord.backend.impl.postgres \
USER_TEST_CONNECTION=connections.postgres_18 \
PYTHONPATH=src:tests python -m pytest tests/rbac -q
```

The other engines named in earlier releases (MySQL, MariaDB, Firebird, Oracle,
SQL Server and the analytical engines) are no longer supported; see
`CHANGELOG.md` for the change.

## Documentation

- [English documentation](docs/en_US/README.md)
- [中文文档](docs/zh_CN/README.md)

## License

Apache-2.0
