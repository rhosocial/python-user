# Policy import/export

`rbac.policy` serialises the RBAC state into a Casbin-shaped dict and restores
it into a live backend. Useful for seeding an environment, diffing policy
between environments, or moving roles between deployments.

The identity system's own starting policy lives in `rbac.defaults`: a policy
dict plus `seed_default_rbac(backend)`, which is exactly `import_policy` with
that dict.

```python
from rhosocial.user.rbac import export_policy, import_policy

blob = export_policy(backend)
# ... store as JSON ...
import_policy(backend, blob, create_missing_users=True)
```

## Shape

```json
{
  "roles": [{"id": 1, "name": "admin"}],
  "permissions": [
    {"id": 1, "name": "read_doc", "resource": "doc", "action": "read",
     "effect": "allow"}
  ],
  "role_permissions": [{"role": "admin", "permission": "read_doc"}],
  "user_roles": [{"user": "alice", "role": "admin"}],
  "groups": [{"id": 1, "name": "staff", "parent_id": null}],
  "user_groups": [{"user": "alice", "group": "staff"}],
  "group_roles": [{"group": "staff", "role": "admin"}],
  "relation_tuples": ["doc:42#viewer@user:7"]
}
```

- `groups`, `user_groups`, `group_roles` and `relation_tuples` appear only
  when their optional modules are registered.
- `user_roles` uses usernames when `user_infos` is registered; otherwise the
  numeric user id is used as a string.

## Import semantics

- Roles are matched by `name`; missing ones are created.
- Permissions are matched by `name`; missing ones are created (with
  `resource`, `action`, `effect`, and optional `instance_id`/`condition`).
- `role_permissions`/`user_roles` are idempotent: existing links are skipped.
- Users referenced by `user_roles` are **not** created unless
  `create_missing_users=True` and the profile module is registered; their
  email becomes `<username>@imported.local`.
- Relation tuples are parsed from the `object:type#relation@subject:type`
  string; malformed entries are skipped.

The return value is a dict of created counts:

```python
{"roles": 1, "permissions": 1, "users": 1,
 "role_permissions": 1, "user_roles": 1,
 "groups": 0, "user_groups": 0, "group_roles": 0,
 "relation_tuples": 1}
```
