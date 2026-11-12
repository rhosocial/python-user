# Architecture

`rhosocial.user` is a **PEP 420 open namespace**: there is no facade module,
and importing a module both exposes its API and registers its tables.

```text
src/rhosocial/user/
├── identity/          users (core)
│   ├── models.py      User model + field declarations
│   ├── profile.py     optional: user_infos + helpers
│   ├── password.py    optional: password_auths
│   └── federation.py  optional: external_identities
├── rbac/              roles / permissions / user_roles / role_permissions
│   ├── models.py      core models + field declarations
│   ├── checker.py     PermissionChecker / AsyncPermissionChecker
│   ├── policy.py      export_policy / import_policy
│   ├── groups.py      optional: groups / user_groups / group_roles
│   ├── rebac.py       optional: relation_tuples
│   └── audits.py      optional: permission_audits
├── audit/             optional: audit_log + event-bus writer
├── cli/               rar-user
├── events.py          leaf event bus
├── links.py           opt-in relation factories
├── _sources.py        model registry for schema creation
└── schema.py          public aggregation entry point
```

## Source registry

Each model module registers its sync model on import; there is no separate
schema module and no per-model DDL builder. The registry decides *which*
models `create_all()` hands to `base.derivation`, which builds the statements:

```python
from rhosocial.user.schema import create_all, registered_domains

create_all(backend)                       # builds exactly what is registered
registered_domains()                      # {domain: [table, ...]}
```

Optional tables exist only when their module was imported:

```python
from rhosocial.user.identity import profile     # user_infos
from rhosocial.user.identity import password    # password_auths
from rhosocial.user.identity import federation  # external_identities
from rhosocial.user.rbac import groups          # groups / user_groups / group_roles
from rhosocial.user.rbac import rebac           # relation_tuples
from rhosocial.user.rbac import audits          # permission_audits
from rhosocial.user import audit                # audit_log
```

`create_all(backend, *, sources=None, skip_existing=False)` builds the
registered set. Pass `sources` to choose a different model set; DDL facts come
from the model declarations and `rhosocial.activerecord.base.derivation` turns
them into statements. For versioned deployment use
`rhosocial.user.migrations` and the ActiveRecord CLI; for a lower-level view,
`schema.create_statements(backend, sources=...)` returns the statements
without executing them.

## Backends and configuration

Every model resolves its backend through `Model.backend()`. Configure one
model and share the backend instance with the rest:

```python
from rhosocial.user.identity import User
from rhosocial.user.identity.profile import UserInfo
from rhosocial.user.rbac import Role, Permission, UserRole, RolePermission

User.configure(cfg, SQLiteBackend)
backend = User.backend()
for model in (UserInfo, Role, Permission, UserRole, RolePermission):
    model.__backend__ = backend
```

`User.configure(cfg, BackendClass)` is the conventional anchor; any model can
be the anchor as long as the others receive the same backend.

## Transaction boundaries

With no foreign keys, multi-row invariants are enforced in a transaction:

- `create_user()` inserts `users` then `user_infos`; a duplicate username or
  email rolls both back.
- `set_password()` deactivates the previous active row and inserts the new one
  in one transaction.
- `delete_user()` removes the profile row before the identity row.

Use `with backend.transaction():` (sync) or `async with backend.transaction():`
for your own multi-row writes.

## Relations are opt-in

Base entities declare no navigation descriptors. Compose them when you want
them:

```python
from rhosocial.user.links import user_with_profile
from rhosocial.user.identity import User

LinkedUser = user_with_profile(User)
user = LinkedUser.find_one(1)
user.info().username
```

Available factories: `user_with_profile`, `user_with_roles`,
`user_with_groups` (requires the `groups` module).

Next: [Getting Started](../getting_started/README.md).
