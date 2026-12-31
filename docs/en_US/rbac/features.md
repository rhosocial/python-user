# Advanced features

All three modules are optional: import them to register their tables.

```python
from rhosocial.user.models.rbac import groups   # RBAC1 inheritance
from rhosocial.user.models.rbac import rebac    # relation tuples
from rhosocial.user.models.rbac import audits   # permission_audits
```

## Default policy

`rhosocial.user.rbac.defaults` ships a starting policy for the identity system
itself. `rar-user init` seeds it by default (`--no-seed` leaves the definitions
empty); an application can call `seed_default_rbac(backend)` instead. Seeding is
idempotent and creates **no users and no groups** — assignment is a deliberate
deployment step.

| Role | Grants |
|---|---|
| `super_admin` | the wildcard permission `*:*` |
| `identity_admin` | every `user.*` permission (users, groups, roles, audits) |
| `group_admin` | `user.groups:admin` plus read access; the scope for a group comes from `group:<id>#admin@user:<id>` |
| `auditor` | read-only across the domain, including `user.audits:read` |
| `user` | `user.self:read` / `user.self:write` |

Permission names are scope strings (`user.users:read`), so a token scope and an
RBAC check spell the same thing. `"*"` in `resource` or `action` is a wildcard;
deny precedence and instance-level rules still apply.

A group administrator needs both halves: the role grants **what**, the relation
tuple grants **where**.

A "scenario admin" for another application is a group carrying that
application's role: create `ghat-admins`, attach `ghat_admin`, add the users.
Members inherit it through RBAC1; no code change is needed.

## Group inheritance (RBAC1)

A group carries roles; a user in a child group inherits the roles attached to
every ancestor group.

```python
from rhosocial.user.models.rbac.groups import Group, GroupRole, UserGroup

parent = Group(name="Admins"); parent.save()
child = Group(name="SuperAdmins", parent_id=parent.id); child.save()

GroupRole(group_id=parent.id, role_id=admin.id).save()
UserGroup(user_id=alice.id, group_id=child.id).save()

PermissionChecker().can(alice, "delete", "user")    # True
```

The ancestor walk is in-memory over one query; the checker is only group-aware
when the module is registered **and** its models are bound to a backend.

`groups.name` is `UNIQUE`; `groups.parent_id` is a plain integer (no foreign
key), so keep the tree consistent in the application.

## ReBAC relation tuples

Zanzibar-style direct tuples:
`<object_type>:<object_id>#relation@<subject_type>:<subject_id>`
(for example `doc:42#viewer@user:7`).

```python
checker.grant_relation("doc", "42", "viewer", "user", "7")
checker.can_via_relation("user", "7", "viewer", "doc", "42")   # True
checker.revoke_relation("doc", "42", "viewer", "user", "7")
```

Tuples complement roles for per-object sharing; either path granting access
is sufficient at the call site. Calls raise a clear `RuntimeError` if the
module was not imported.

## ABAC conditions

`Permission.condition` is a small expression evaluated against
`resource_attrs` and the user object:

```text
status==draft
owner_id==user.id
dept==sales and level>=5
tier exists
role in [admin, owner]
```

Supported operators: `==`, `!=`, `>`, `>=`, `<`, `<=`, `in`, `not in`,
`exists`, `and`, `or`, parentheses, and `user.<field>` references.

The parser is recursive-descent; `eval` is never used, and an unparseable
condition evaluates to `False` (fail-closed).

```python
Permission(name="edit_draft", resource="doc", action="edit",
           condition="status==draft")
```

## Persisting decisions

`permission_audits` is an append-only decision log. Wire the checker's
`on_decision` callback to it:

```python
from rhosocial.user.models.rbac import audits          # registers permission_audits
from rhosocial.user.models.rbac.audits import PermissionAudit
from rhosocial.user.rbac import PermissionChecker


def write_audit(event):
    PermissionAudit(
        user_id=event["user_id"], action=event["action"],
        resource=event["resource"], instance_id=event["instance_id"],
        allowed=event["allowed"], reason=event["reason"],
    ).save()


checker = PermissionChecker(on_decision=write_audit)
```

This log records **decisions**. The separate [audit module](../audit/README.md)
records **entity changes**.

Async twins exist for the ReBAC methods on `AsyncPermissionChecker`.
