# RBAC

核心包建模角色、权限及其赋值。

## 模型

| 模型 | 表 | 说明 |
|---|---|---|
| `Role` | `roles` | `name` 唯一；可选 `description` |
| `Permission` | `permissions` | `name`（唯一）、`resource`、`action`、`effect`（`allow`/`deny`）、可选 `instance_id`、可选 ABAC `condition` |
| `UserRole` | `user_roles` | 复合主键 `(user_id, role_id)` |
| `RolePermission` | `role_permissions` | 复合主键 `(role_id, permission_id)` |

```python
from rhosocial.user.rbac import Role, Permission, UserRole, RolePermission

admin = Role(name="admin"); admin.save()
read_doc = Permission(name="read_doc", resource="doc", action="read")
read_doc.save()
RolePermission(role_id=admin.id, permission_id=read_doc.id).save()
UserRole(user_id=alice.id, role_id=admin.id).save()
```

## 判定流水线

`checker.can(user, action, resource)` 依次处理：

1. **直接角色** — `UserRole → RolePermission → Permission`。
2. **组角色**（只有注册了 `rbac.groups` 时）— 用户所在组，加上沿 `parent_id`
   的全部祖先组。
3. **ABAC 过滤** — `condition` 不成立的权限被剔除。
4. **实例层** — 若存在精确 `instance_id` 的适用权限，整层替换通配层。
5. **deny 优先** — 生效层中任何 `deny` 胜出。

```python
from rhosocial.user.rbac import PermissionChecker

checker = PermissionChecker(ttl_seconds=60)
checker.can(alice, "read", "doc")                          # bool
checker.can(alice, "edit", "doc", instance="42")           # 实例层
checker.can(alice, "edit", "doc", resource_attrs={"status": "draft"})
```

## 缓存与失效

判定结果在进程内缓存 `ttl_seconds`（默认 60），键为
`(user_id, action, resource, instance, attrs)`。角色或权限变更后调用
`checker.invalidate(user_id)`，或使用更短的 TTL。

缓存按设计不是线程安全的；多进程部署请替换为共享存储（接口很小）。

## 赋值 helper

```python
checker.assign_roles_to_users([alice.id, bob.id], [admin.id])  # 幂等
checker.revoke_role(alice.id, admin.id)
```

两者都会失效受影响用户的缓存。

## 异步

`AsyncPermissionChecker` 镜像所有方法，调用时需要 `await`：

```python
from rhosocial.user.rbac import AsyncPermissionChecker

checker = AsyncPermissionChecker()
assert await checker.can(alice, "read", "doc")
```

## 决策审计钩子

传入 `on_decision` 可记录判定；回调收到包含 `user_id`、`action`、`resource`、
`instance_id`、`allowed`、`reason` 的字典。

```python
events = []
checker = PermissionChecker(on_decision=events.append)
```

持久化到 `permission_audits` 见[进阶能力](features.md)。
