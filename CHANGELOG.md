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
- **Backends**: SQLite, PostgreSQL, MySQL 8.0.19+, MariaDB 10.6+; Firebird
  best-effort.
- **Sync/async symmetry**: every API has an `Async` twin.

### Notes

- Requires `rhosocial-activerecord >= 1.0.0.dev30`. Models declare table
  facts by overriding accessors (`table_name()`, `primary_key()`, …) and mix
  in `DefaultTimestampMixin`.
- The DDL layer targets `CreateTableStatement` / `DropTableStatement` with
  dialect-carrying nodes; `pk` / `not_null` / `default` / `composite_pk` take
  the dialect first, and `unique` / `create_table` are public exports of
  `rhosocial.user.schema`.
- Backend FQNs are PEP 420 packages: classes come from `<fqn>.backend`, the
  connection config from `<fqn>.config`.
- Columns that take part in a primary key, `UNIQUE` constraint or index are
  bounded `VARCHAR`s, so MySQL, MariaDB and Firebird can create them.
