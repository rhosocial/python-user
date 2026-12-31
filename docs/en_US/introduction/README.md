# Introduction

`rhosocial-user` adds identity and authorization to applications built on
[rhosocial-activerecord](https://github.com/rhosocial/python-activerecord).

```python
from rhosocial.user.identity import User
from rhosocial.user.models.identity.profile import create_user
from rhosocial.user.rbac import (
    Role, Permission, RolePermission, UserRole, PermissionChecker,
)

admin = Role(name="admin"); admin.save()
read_doc = Permission(name="read_doc", resource="doc", action="read")
read_doc.save()
RolePermission(role_id=admin.id, permission_id=read_doc.id).save()

alice = create_user("alice", "alice@acme.io")
UserRole(user_id=alice.id, role_id=admin.id).save()

checker = PermissionChecker()
checker.can(alice, "read", "doc")     # True
checker.can(alice, "write", "doc")    # False
```

## What it provides

- **`users`** — one row per user: `id`, timestamps and `session_epoch`.
- **Optional profile** (`rhosocial.user.models.identity.profile`) — `user_infos`: username,
  email, display name, status, with `UNIQUE(username)` / `UNIQUE(email)` enforced
  by the database. The reference application re-exports it from
  `rhosocial.user_app.profile`.
- **Helpers** — `create_user`, `find_by_username`, `find_by_email`,
  `update_identity`, `delete_user`, each with an async twin; they live in the
  profile module because they operate on its table.
- **RBAC core** — `Role`, `Permission`, `UserRole`, `RolePermission`,
  deny precedence, instance-level overrides (RBAC2), an in-process TTL
  decision cache, and batch assignment helpers.
- **Optional modules** — password records, external identity links, group
  inheritance (RBAC1), ReBAC relation tuples, decision audit, entity-change
  audit.
- **`rar-user` CLI** — deployment (`init`, `schema`), users, roles,
  permissions, `check` (with `--explain`) and `matrix`.
- **Sync/async symmetry** — every API has an `Async` twin with the same name.

## Glossary

| Term | Meaning |
|---|---|
| **user** | one row in `users`, identified by `id` |
| **profile** | an optional 1:1 row in `user_infos`: username, email, display name, status |
| **identifier** | a unique attribute used to find a user, e.g. `username` or `email` |
| **role** | a named bundle of permissions |
| **permission** | a `resource` + `action` pair, optionally scoped to an `instance_id`, with an `allow`/`deny` effect and an optional ABAC `condition` |
| **assignment** | a `UserRole` or `RolePermission` join row |
| **decision** | the result of `checker.can(user, action, resource)` |
| **deny precedence** | if any effective permission says `deny`, the decision is `False` |
| **instance tier** | a permission with an exact `instance_id` replaces the wildcard tier |
| **optional module** | code that registers its own tables only when imported |

Next: [Architecture](architecture.md).
