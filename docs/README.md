# rhosocial-user

Identity and RBAC authorization for
[rhosocial-activerecord](https://github.com/rhosocial/python-activerecord).

## Documentation / 文档

Please select your language / 请选择语言:

- [English Documentation](en_US/README.md)
- [中文文档 (Chinese)](zh_CN/README.md)

## Key points

- `users` is the identity anchor; concrete profile tables (username / email /
  display name / status) belong to the application, with a shipped reference
  implementation in `rhosocial.user.app.local`.
- **RBAC core** — roles, permissions and assignments with deny precedence,
  instance-level overrides and ABAC conditions.
- **Optional modules** (adopt-by-import): password credentials, external
  identity links, group inheritance (RBAC1), ReBAC relation tuples,
  permission-decision audit, entity-change audit.
- **`rar-user` CLI** and sync/async symmetric APIs.
- Backend: PostgreSQL (`rhosocial-activerecord-postgres`); SQLite is only a
  zero-configuration fixture for the pure-logic test suite.

## License

Documentation: CC BY-NC-ND 4.0 (see [LICENSE](LICENSE)).
Code: Apache-2.0.
