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
- **Default web application** (`rhosocial.user_app.web`): Keycloak
  authorization-code + PKCE login, a signed HttpOnly session cookie, a second
  `RHOSOCIAL_ACCESS` cookie carrying the access token for sibling resource
  servers, and JIT creation of the local user plus the `external_identities`
  link on first sight. The REST shell is mounted on the same ASGI app; the
  session cookie carries no token and no RBAC decision.
- **Management pages** (`/admin`): server-rendered users, groups, roles and
  audits, guarded by the local RBAC graph; assigning a role is a
  CSRF-protected POST.
- **Re-appliable provisioning**: the named query
  `rhosocial.user.models.impl.postgres.schema.create_index` takes `if_not_exists` (omitted
  keeps the index declaration, so existing output is unchanged), and
  `user_infos.status` now renders `DEFAULT 'active'` so a raw insert or a
  backfill lands where an ORM write does.

### Changed

- **The ActiveRecord side lives under `models/`, the vendor side under
  `models/impl/<vendor>`.** Every model definition and its data logic moved to
  `rhosocial.user.models.{identity,rbac,audit,integration}` (plus
  `rhosocial.user.models.links`); the DDL named queries and the ordered
  migrations moved to `rhosocial.user.models.impl.postgres.{schema,migration}`
  (declarations → statements translation: `.ddl`). PostgreSQL is the only
  supported vendor, so a second one becomes a sibling package under
  `models/impl/` rather than another branch inside `postgres/`. Old paths
  (`rhosocial.user.schema`, `.migrations`, `._ddl`, `.links`,
  `rhosocial.user.ddl.*`, and the module spellings of the moved identity/rbac
  tables) are gone — no re-export shims. `identity`/`rbac`/`audit`/`integration`
  keep the contracts that touch no ORM (session codec, login surface, decision
  engine, snapshot DTO) and still re-export the models they anchor. The
  in-process namespace creator is now `schema.create_namespace(_async)` so it
  does not collide with the `create_schema` named query it applies.
- **PostgreSQL is the only supported backend.** The `mysql`, `mariadb`,
  `firebird`, `sqlserver`, `oracle` and `all-backends` extras are removed;
  `postgres` remains, and SQLite is kept only as the zero-configuration
  in-memory fixture for the pure-logic test suite.
- **Profiles are required by default.** `UserAccountSource` /
  `AsyncUserAccountSource` report `NO_PROFILE_STATUS` for an account with no
  profile row, so sign-in, sessions and tokens refuse it; pass
  `require_profile=False` for a deployment that keeps no profile row. A
  source left on the default without a `status_model` raises at
  construction, since it could never see the row it requires. `rar-user token
  issue` refuses to mint a token verification would immediately reject.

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
  and `rhosocial.user.models.impl.postgres.migration` adds versions,
  dependencies and a group transaction.
- Backend FQNs are PEP 420 packages: classes come from `<fqn>.backend`, the
  connection config from `<fqn>.config`.
- Columns that take part in a primary key, `UNIQUE` constraint or index are
  bounded `VARCHAR`s, not `TEXT`.
