# Changelog

## 1.0.0 (Unreleased)

First release of rhosocial-user — identity and RBAC authorization for
rhosocial-activerecord.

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
- **Backends**: SQLite, PostgreSQL, MySQL 8.0.19+, MariaDB 10.6+ and
  Firebird 5; the schema migration contract is exercised sync and async on
  all five. Oracle, SQL Server and analytical engines are out of scope.
- **Sync/async symmetry**: every API has an `Async` twin.

### Notes

- Requires `rhosocial-activerecord` from the `release/v1.0.0.dev30` branch
  (git-pinned in `pyproject.toml`). Models declare table facts by overriding
  accessors (`table_name()`, `primary_key()`, …) and mix in
  `DefaultTimestampMixin`; the integer PK comes from `IntegerPKMixin`, so
  models do not redeclare `id`.
- Backend packages are available as extras (`postgres`, `mysql`, `mariadb`,
  `firebird`, `sqlserver`, `oracle`, or `all-backends`), pinned to their
  respective release branches.
- The DDL layer targets `base.derivation`: models declare field facts,
  `schema.create_statements()` turns them into `CREATE` / `DROP` statements,
  and `rhosocial.user.migrations` adds versions, dependencies and a group
  transaction.
- Backend FQNs are PEP 420 packages: classes come from `<fqn>.backend`, the
  connection config from `<fqn>.config`.
- Columns that take part in a primary key, `UNIQUE` constraint or index are
  bounded `VARCHAR`s, so MySQL, MariaDB and Firebird can create them.
