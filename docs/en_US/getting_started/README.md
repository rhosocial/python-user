# Getting Started

Three steps: install, configure a backend, create users and roles.

- [Installation](installation.md)
- [Quick Start](quick_start.md)
- [Troubleshooting](troubleshooting.md)

## Minimum supported versions

- Python >= 3.10 (the test suite runs on 3.15 as well)
- `rhosocial-activerecord` @ `release/v1.0.0.dev30` (git-pinned)
- A backend: PostgreSQL is the only supported one and needs
  `rhosocial-activerecord-postgres` plus its driver

## The shape of the library

```text
users                      identity (core)
  │
  ├─ user_infos            optional example profile
  │
  └─ user_roles ── roles ── role_permissions ── permissions
```

Optional modules add credentials, external links, groups, ReBAC tuples and
audit tables; see [Identity](../identity/README.md) and [RBAC](../rbac/README.md).
