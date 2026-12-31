# `rhosocial.user.rbac` — the authorization graph and decision engine

`rbac` owns everything between "who is this user" and "may they do this":
roles, permissions, the decision engine, ABAC conditions, a decision cache,
policy import/export and optional FastAPI guards. The tables and their data
logic live in `rhosocial.user.models.rbac` (`models/rbac/`, no `__init__.py`),
next to the decision engine in this package; it sits **on top of**
[`identity`](../models/identity/README.md).

## Core tables

```mermaid
erDiagram
    USER ||--o{ USER_ROLE : holds
    ROLE ||--o{ USER_ROLE : assigned
    ROLE ||--o{ ROLE_PERMISSION : grants
    PERMISSION ||--o{ ROLE_PERMISSION : granted
```

| Model | Role |
|---|---|
| `Role` | named bundle of permissions (`UNIQUE(name)`) |
| `Permission` | `resource` + `action` (+ `instance_id`, `condition`, `effect`) |
| `UserRole`, `RolePermission` | join tables, composite primary keys |

Optional modules register on import and add tables:

| Module | Tables |
|---|---|
| `models.rbac.groups` | `groups` (`parent_id` tree), `user_groups`, `group_roles` |
| `models.rbac.rebac` | `relation_tuples` (Zanzibar `resource#relation@subject`) |
| `models.rbac.audits` | `permission_audits` (decision log) |

Nothing above is created by `create_all()` unless the module was imported.
`run_migrations(backend)` targets the full library schema and imports these
optional modules itself.

## Decision pipeline

```mermaid
flowchart TD
    A["can(user, action, resource, instance?, resource_attrs?)"] --> B{"decision cache hit?"}
    B -- yes --> Z["return decision (+ audit hook)"]
    B -- no --> C["direct roles<br/>UserRole -> RolePermission -> Permission"]
    C --> D["group roles (if rbac.groups is registered)<br/>UserGroup -> ancestor groups -> GroupRole -> Permission"]
    D --> E["ABAC filter<br/>Permission.condition vs resource_attrs / user"]
    E --> F{"instance-specific permission exists?"}
    F -- yes --> G["instance tier"]
    F -- no --> H["wildcard tier (instance_id IS NULL)"]
    G --> I{"any deny in tier?"}
    H --> I
    I -- yes --> J["False"]
    I -- no --> K{"any allow in tier?"}
    K -- yes --> L["True"]
    K -- no --> J
    J --> M["cache + audit hook"]
    L --> M
    M --> Z
```

Four rules make the outcome predictable:

1. **RBAC1 inheritance** — group roles propagate up `parent_id`; the walk is
   in-memory over one query.
2. **Deny precedence** — inside the effective tier, any `deny` beats every
   `allow`.
3. **Instance override (RBAC2)** — a permission with a matching `instance_id`
   replaces the wildcard tier entirely instead of blending with it.
4. **Fail-closed ABAC** — an unknown operator or a parse error evaluates to
   `False`, never to "allow".
5. **Wildcards** — `"*"` in `resource` or `action` matches anything; the preset
   `super_admin` carries one `(*, *)` permission. Deny precedence and the
   instance tier still apply.

## Default policy

`rbac.defaults` ships the identity system's starting roles and permissions
(`super_admin`, `identity_admin`, `group_admin`, `auditor`, `user`). Permission
names are scope strings (`user.users:read`). `rar-user init` seeds it
idempotently; `seed_default_rbac(backend)` is the programmatic entry point.
Seeding creates no users and no groups. `group_admin` is a capability only: the
scope for a specific group is the relation tuple
`group:<id>#admin@user:<id>`.

## Usage

```python
from rhosocial.user.rbac import (
    PermissionChecker, Role, Permission, RolePermission, UserRole,
)

admin = Role(name="admin"); admin.save()
read_doc = Permission(name="read_doc", resource="doc", action="read")
read_doc.save()
RolePermission(role_id=admin.id, permission_id=read_doc.id).save()
UserRole(user_id=alice.id, role_id=admin.id).save()

checker = PermissionChecker(ttl_seconds=30)
checker.can(alice, "read", "doc")                     # True
checker.can(alice, "write", "doc")                    # False

checker.assign_roles_to_users([alice.id, bob.id], [admin.id])
checker.invalidate(alice.id)                          # after a mutation
```

`AsyncPermissionChecker` mirrors every method (`await checker.can(...)`).

### ReBAC (relation tuples, optional)

```python
from rhosocial.user.models.rbac import rebac   # registers relation_tuples

checker.grant_relation("doc", "42", "viewer", "user", "alice")
checker.can_via_relation("user", "alice", "viewer", "doc", "42")
```

Tuples complement role checks for per-object sharing; they do not replace the
role graph. Calling these without importing `rebac` raises a clear error.

### ABAC conditions

`Permission.condition` is a small language evaluated against
`resource_attrs` and the user object:

```text
dept == eng and level >= 5
owner == user.username or user.role in [admin, owner]
tier exists
```

Parsed by a recursive-descent parser — `eval` is never used, and anything
unparseable is `False`.

### Policy import/export & FastAPI

```python
from rhosocial.user.rbac.policy import export_policy, import_policy
blob = export_policy(backend)     # Casbin-shaped JSON-able dict
import_policy(backend, blob, create_missing_users=True)

from rhosocial.user.rbac.fastapi import require_permission
@app.delete("/docs/{doc_id}", dependencies=[
    Depends(require_permission("delete", "doc"))])
def delete_doc(doc_id: str): ...
```

`rbac.fastapi` is optional — importing `rbac` never imports FastAPI.

## Caching and audit

- **Decision cache** (`rbac.cache.TTLCache`) is keyed by
  `(user_id, action, resource, instance, attrs)`. It is in-process and not
  thread-safe by design: call `invalidate(user_id)` after any role or
  permission mutation, or run with a short TTL.
- **`permission_audits`** records *decisions* (`on_decision` hook). It is not
  the same as the `audit` domain, which records *entity changes* from the
  event bus. Adopt one, the other, or both.

## Design notes

- **`checker.can` takes a `User` instance**, not an id: the ABAC evaluator
  needs user attributes (`user.<field>`).
- **Bulk helpers are the supported write path** (`assign_roles_to_users`,
  `revoke_role`); they keep the join tables and cache invalidation in one
  place.
- **Assignment is not membership-checked** because there is no membership
  table; validate users/roles in the application before assigning.
- **Tables are created through the registry**: importing `rbac` registers the
  four core tables; optional modules add theirs when imported.

## See also

- [`../models/identity/README.md`](../models/identity/README.md) — `User` and credentials
- `rhosocial.user.models.links.user_with_roles()` / `user_with_groups()` — opt-in
  navigation factories
