# RBAC

The core package models roles, permissions and their assignments.

## Models

| Model | Table | Notes |
|---|---|---|
| `Role` | `roles` | `name` is `UNIQUE`; optional `description` |
| `Permission` | `permissions` | `name` (`UNIQUE`), `resource`, `action`, `effect` (`allow`/`deny`), optional `instance_id`, optional ABAC `condition` |
| `UserRole` | `user_roles` | composite PK `(user_id, role_id)` |
| `RolePermission` | `role_permissions` | composite PK `(role_id, permission_id)` |

```python
from rhosocial.user.rbac import Role, Permission, UserRole, RolePermission

admin = Role(name="admin"); admin.save()
read_doc = Permission(name="read_doc", resource="doc", action="read")
read_doc.save()
RolePermission(role_id=admin.id, permission_id=read_doc.id).save()
UserRole(user_id=alice.id, role_id=admin.id).save()
```

## Decision pipeline

`checker.can(user, action, resource)` evaluates:

1. **Direct roles** — `UserRole → RolePermission → Permission`.
2. **Group roles** (only when `rbac.groups` is registered) — the user's groups
   plus every ancestor group via `parent_id`.
3. **ABAC filter** — a permission whose `condition` does not hold is dropped.
4. **Instance tier** — if any applicable permission has an exact
   `instance_id`, it replaces the wildcard tier entirely.
5. **Deny precedence** — any `deny` in the effective tier wins.

```python
from rhosocial.user.rbac import PermissionChecker

checker = PermissionChecker(ttl_seconds=60)
checker.can(alice, "read", "doc")                          # bool
checker.can(alice, "edit", "doc", instance="42")           # instance tier
checker.can(alice, "edit", "doc", resource_attrs={"status": "draft"})
```

## Cache and invalidation

Decisions are cached in-process for `ttl_seconds` (default 60), keyed by
`(user_id, action, resource, instance, attrs)`. After any role or permission
mutation call `checker.invalidate(user_id)`, or use a short TTL.

The cache is not thread-safe by design; replace it with a shared store for
multi-process deployments (the interface is small).

## Assignment helpers

```python
checker.assign_roles_to_users([alice.id, bob.id], [admin.id])  # idempotent
checker.revoke_role(alice.id, admin.id)
```

Both invalidate the affected users' cache.

## Async

`AsyncPermissionChecker` mirrors every method; `await` the calls:

```python
from rhosocial.user.rbac import AsyncPermissionChecker

checker = AsyncPermissionChecker()
assert await checker.can(alice, "read", "doc")
```

## Decision audit hook

Pass `on_decision` to record decisions; the callback receives a dict with
`user_id`, `action`, `resource`, `instance_id`, `allowed` and `reason`.

```python
events = []
checker = PermissionChecker(on_decision=events.append)
```

See [Advanced features](features.md) to persist them in `permission_audits`.
