# Changelog

## 1.0.0 (Unreleased)

First release of rhosocial-user — identity and RBAC authorization for
rhosocial-activerecord.

### Added

- **Default RBAC policy** (`rhosocial.user.rbac.defaults`): the preset roles
  `super_admin`, `identity_admin`, `group_admin`, `auditor` and `user`, with
  scope-shaped permissions (`user.users:read`). `rar-user init` seeds it
  idempotently (`--no-seed` to skip); seeding creates no users or groups.
  `"*"` in a permission's `resource` or `action` is now a wildcard, so
  `super_admin` covers a new permission without editing the role.
- **Default web application** (`rhosocial.user.app.agentplane.web`): Keycloak
  authorization-code + PKCE login, a signed HttpOnly session cookie, a second
  `RHOSOCIAL_ACCESS` cookie carrying the access token for sibling resource
  servers, and JIT creation of the local user plus the `external_identities`
  link on first sight. The REST shell is mounted on the same ASGI app; the
  session cookie carries no token and no RBAC decision.
- **Management pages** (`/admin`): server-rendered users, groups, roles and
  audits, guarded by the local RBAC graph; assigning a role is a
  CSRF-protected POST.

### Changed

- **One distribution with a local identity system**: `rhosocial-user` now
  ships `rhosocial.user.app.local` (password login, durable hashed sessions
  and access tokens, step-up, self-service, admin pages and `rar-user`)
  alongside the framework; the `[local]` extra carries its web stack. The
  Keycloak-backed shell moved to `rhosocial.user.app.agentplane` and is
  excluded from the wheel. `requires-python` is now `>=3.10`, and the retired
  `rhosocial.user_app` package and `apps/user_app` distribution are gone.
- **PostgreSQL is the only supported backend.** The `mysql`, `mariadb`,
  `firebird`, `sqlserver`, `oracle` and `all-backends` extras are removed;
  `postgres` remains, and SQLite is kept only as the zero-configuration
  in-memory fixture for the pure-logic test suite.

### Highlights

- **Identity** (`rhosocial.user.identity`): `users` holds `id` and timestamps.
  An optional example profile (`user_infos`) adds `username`, `email`,
  `display_name` and `status`, with unique username and email enforced by the
  database.
- **RBAC core** (`rhosocial.user.rbac`): roles, permissions and assignments
  with deny precedence, instance-level overrides (RBAC2), ABAC conditions,
  a TTL decision cache and policy import/export.
- **Optional modules** (adopt-by-import): the example profile, password
  records, external identity links, group inheritance (RBAC1), ReBAC relation
  tuples, permission-decision audit and entity-change audit.
- **CLI** `rar-user`: two-level grammar, FQN backend/connection contract,
  deployment preflight (`schema show`) and user/role/permission/check
  commands.
- **Backend**: PostgreSQL only. The schema and migration contract are exercised
  sync and async against PostgreSQL 18; SQLite is kept only as the in-memory
  fixture for the pure-logic test suite. Other engines are out of scope.
- **Sync/async symmetry**: every API has an `Async` twin.

### Notes

- Requires `rhosocial-activerecord` from the `release/v1.0.0.dev30` branch
  (git-pinned in `pyproject.toml`). Models declare table facts by overriding
  accessors (`table_name()`, `primary_key()`, …) and mix in
  `DefaultTimestampMixin`; the integer PK comes from `IntegerPKMixin`, so
  models do not redeclare `id`.
- The `postgres` extra installs the only supported backend package
  (`rhosocial-activerecord-postgres`), pinned to its release branch. Other
  backend extras are not provided.
- The DDL layer targets `base.derivation`: models declare field facts,
  `schema.create_statements()` turns them into `CREATE` / `DROP` statements,
  and `rhosocial.user.migrations` adds versions, dependencies and a group
  transaction.
- Backend FQNs are PEP 420 packages: classes come from `<fqn>.backend`, the
  connection config from `<fqn>.config`.
- Columns that take part in a primary key, `UNIQUE` constraint or index are
  bounded `VARCHAR`s, not `TEXT`.
