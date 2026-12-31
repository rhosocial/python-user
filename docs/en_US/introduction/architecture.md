# Architecture

`rhosocial.user` is a **PEP 420 open namespace**: there is no facade module,
and importing a module both exposes its API and registers its tables.

```text
src/rhosocial/user/
├── models/            every ActiveRecord definition and its data logic
│   ├── identity/      users (core)
│   │   ├── models.py      User model + field declarations
│   │   ├── profile.py     optional: user_infos (username / email / status)
│   │   ├── password.py    optional: password_auths
│   │   ├── federation.py  optional: external_identities
│   │   ├── token.py       optional: local_tokens
│   │   └── deletion.py    optional: deletion requests / tombstones
│   ├── rbac/          roles / permissions / user_roles / role_permissions
│   │   ├── models.py      core models + field declarations
│   │   ├── groups.py      optional: groups / user_groups / group_roles
│   │   ├── rebac.py       optional: relation_tuples
│   │   └── audits.py      optional: permission_audits
│   ├── audit/         optional: audit_log
│   ├── integration/   optional: directory_deletions + app_* projection tables
│   ├── links.py       opt-in relation factories
│   └── impl/
│       └── postgres/  the one supported vendor (a second vendor is a sibling package)
│           ├── ddl.py         declarations → that dialect's typed statements
│           ├── schema.py      DDL named queries + create_all / drop_all
│           └── migration.py   ordered versions v001–v004
├── identity/          contracts: local session codec, mountable login surface
├── rbac/              the decision engine: checker / policy / defaults
├── audit/             event-bus subscription writing into models/audit
├── integration/       snapshot contract (directory.py) + HTTP client
├── events.py          leaf event bus
└── _sources.py        model registry for schema creation
```

```text
apps/user_app/src/rhosocial/user_app/  the reference application
├── profile.py         re-exports rhosocial.user.models.identity.profile
├── links.py           user_with_profile
├── migrations.py      application table migration
└── cli/               rar-user (application composition root)
```

## Model relationships

Tables are grouped by the domain that registers them. Solid edges are the
navigation relations the library builds helpers for; dotted edges are logical
links resolved by the application (ReBAC subjects, audit actors). **No edge is
a database foreign key** — the schema declares none, so delete order and
cross-table invariants are enforced in transactions (see
[Transaction boundaries](#transaction-boundaries)).

```mermaid
flowchart LR
    subgraph ID_CORE["identity · core"]
        users["users<br/>id, created_at, updated_at"]
    end

    subgraph ID_OPT["identity · optional"]
        user_infos["user_infos<br/>user_id PK/UK"]
        password_auths["password_auths<br/>user_id"]
        external_identities["external_identities<br/>user_id, (provider, subject) UK"]
    end

    subgraph RBAC_CORE["rbac · core"]
        roles["roles<br/>name UK"]
        permissions["permissions<br/>name UK"]
        user_roles["user_roles<br/>(user_id, role_id) PK"]
        role_permissions["role_permissions<br/>(role_id, permission_id) PK"]
    end

    subgraph RBAC_OPT["rbac · optional"]
        groups["groups<br/>name UK, parent_id → self"]
        user_groups["user_groups<br/>(user_id, group_id) PK"]
        group_roles["group_roles<br/>(group_id, role_id) PK"]
        relation_tuples["relation_tuples<br/>5-column PK"]
        permission_audits["permission_audits<br/>user_id (nullable)"]
    end

    subgraph AUDIT_OPT["audit · optional"]
        audit_log["audit_log<br/>entity_type + entity_id, actor_user_id"]
    end

    users -->|"user_id · 1:1"| user_infos
    users -->|"user_id · 1:N"| password_auths
    users -->|"user_id · 1:N"| external_identities
    users -->|"user_id"| user_roles
    user_roles -->|"role_id"| roles
    roles -->|"role_id"| role_permissions
    role_permissions -->|"permission_id"| permissions
    users -->|"user_id"| user_groups
    user_groups -->|"group_id"| groups
    groups -->|"group_id"| group_roles
    group_roles -->|"role_id"| roles
    users -.->|"subject_type + subject_id"| relation_tuples
    users -.->|"user_id"| permission_audits
    users -.->|"actor_user_id"| audit_log
```

Optional tables appear only when their module is imported; see
[Source registry](#source-registry).

## Source registry

Each model module registers its sync model on import; there is no separate
schema module and no per-model DDL builder. The registry decides *which*
models `create_all()` hands to `base.derivation`, which builds the statements:

```python
from rhosocial.user.models.impl.postgres.schema import create_all, registered_domains

create_all(backend)                       # builds exactly what is registered
registered_domains()                      # {domain: [table, ...]}
```

Optional tables exist only when their module was imported:

```python
from rhosocial.user.models.identity import profile     # user_infos
from rhosocial.user.models.identity import password    # password_auths
from rhosocial.user.models.identity import federation  # external_identities
from rhosocial.user.models.rbac import groups          # groups / user_groups / group_roles
from rhosocial.user.models.rbac import rebac           # relation_tuples
from rhosocial.user.models.rbac import audits          # permission_audits
from rhosocial.user import audit                # audit_log
```

`create_all(backend, *, sources=None, skip_existing=False)` builds the
registered set. Pass `sources` to choose a different model set; DDL facts come
from the model declarations and `rhosocial.activerecord.base.derivation` turns
them into statements. For versioned deployment use
`rhosocial.user.models.impl.postgres.migration` and the ActiveRecord CLI; for a lower-level view,
`schema.create_statements(backend, sources=...)` returns the statements
without executing them.

## Backends and configuration

Every model resolves its backend through `Model.backend()`. Configure one
model and share the backend instance with the rest:

```python
from rhosocial.activerecord.backend.impl.postgres.backend import PostgresBackend
from rhosocial.activerecord.backend.impl.postgres.config import (
    PostgresConnectionConfig,
)
from rhosocial.user.identity import User
from rhosocial.user.models.identity.profile import UserInfo
from rhosocial.user.rbac import Role, Permission, UserRole, RolePermission

cfg = PostgresConnectionConfig(
    host="localhost", port=5432, database="app",
    username="app", password="<password>", sslmode="prefer",
)
User.configure(cfg, PostgresBackend)
backend = User.backend()
for model in (UserInfo, Role, Permission, UserRole, RolePermission):
    model.__backend__ = backend
```

`User.configure(cfg, BackendClass)` is the conventional anchor; any model can
be the anchor as long as the others receive the same backend. PostgreSQL is
the only supported backend.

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
from rhosocial.user_app.links import user_with_profile
from rhosocial.user.identity import User

LinkedUser = user_with_profile(User)
user = LinkedUser.find_one(1)
user.info().username
```

Available factories: `user_with_profile`, `user_with_roles`,
`user_with_groups` (requires the `groups` module).

Next: [Getting Started](../getting_started/README.md).
