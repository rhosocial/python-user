# 简介

`rhosocial-user` 为基于
[rhosocial-activerecord](https://github.com/rhosocial/python-activerecord)
的应用提供身份与授权。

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

## 提供什么

- **`users`** — 每用户一行：`id`、时间戳与 `session_epoch`。
- **可选信息表**（`rhosocial.user.models.identity.profile`）— `user_infos`：
  username、email、display_name、status，并由数据库强制
  `UNIQUE(username)` / `UNIQUE(email)`。参考应用从 `rhosocial.user_app.profile`
  复用同一模块。
- **Helper** — `create_user`、`find_by_username`、`find_by_email`、
  `update_identity`、`delete_user`，每个都有 async 孪生；位于信息表模块，
  因为它们操作的是该表。
- **RBAC 核心** — `Role`、`Permission`、`UserRole`、`RolePermission`，
  deny 优先、实例级覆盖（RBAC2）、进程内 TTL 决策缓存、批量赋值。
- **可选模块** — 密码记录、外部身份链接、组继承（RBAC1）、
  ReBAC 关系元组、决策审计、实体变更审计。
- **`rar-user` CLI** — 建表（`init`、`schema`）、用户、角色、权限、
  `check`（含 `--explain`）与 `matrix`。
- **同步/异步对称** — 每个 API 都有同名 `Async` 版本。

## 术语表

| 术语 | 含义 |
|---|---|
| **user** | `users` 中的一行，由 `id` 标识 |
| **profile** | 可选的 1:1 `user_infos` 行：username、email、display_name、status |
| **identifier** | 用于查找用户的唯一属性，例如 `username` 或 `email` |
| **role** | 一组命名权限 |
| **permission** | `resource` + `action`，可选 `instance_id`，带 `allow`/`deny` 效果与可选 ABAC `condition` |
| **assignment** | `UserRole` 或 `RolePermission` 关联行 |
| **decision** | `checker.can(user, action, resource)` 的结果 |
| **deny precedence** | 生效层中只要有一条 `deny`，判定即为 `False` |
| **instance tier** | 带精确 `instance_id` 的权限优先于通配层 |
| **optional module** | 只有 import 时才注册自己表的模块 |

下一步：[架构](architecture.md)。
