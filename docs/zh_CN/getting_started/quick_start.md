# 快速开始

一个可以直接跑通的 PostgreSQL 示例。

```python
from rhosocial.activerecord.backend.impl.postgres.backend import PostgresBackend
from rhosocial.activerecord.backend.impl.postgres.config import (
    PostgresConnectionConfig,
)

from rhosocial.user.models.impl.postgres.schema import create_all
from rhosocial.user.identity import User
from rhosocial.user.models.identity.profile import (
    UserInfo, create_user, find_by_username, user_info,
)
from rhosocial.user.rbac import (
    Role, Permission, UserRole, RolePermission, PermissionChecker,
)

# 1. 配置一个模型，再把同一个 backend 分给其余模型
cfg = PostgresConnectionConfig(
    host="localhost", port=5432, database="app",
    username="app", password="<password>", sslmode="prefer",
)
User.configure(cfg, PostgresBackend)
backend = User.backend()
for model in (UserInfo, Role, Permission, UserRole, RolePermission):
    model.__backend__ = backend

# 2. 创建已注册的表
create_all(backend)

# 3. 播种角色、权限及其关联
admin = Role(name="admin")
admin.save()
read_doc = Permission(name="read_doc", resource="doc", action="read")
read_doc.save()
RolePermission(role_id=admin.id, permission_id=read_doc.id).save()

# 4. 创建用户（身份 + 信息表在同一个事务里），并赋角色
alice = create_user("alice", "alice@acme.io")
UserRole(user_id=alice.id, role_id=admin.id).save()

# 5. 判定
checker = PermissionChecker()
assert checker.can(alice, "read", "doc") is True
assert checker.can(alice, "write", "doc") is False

# 6. 查找与更新
assert find_by_username("alice").id == alice.id
assert user_info(alice).status == "active"
```

## 为什么一个人两张表？

`users` 是身份行；`user_infos` 保存属性。拆开让身份行保持很小，
并允许你用自己的模型替换信息表。见[可选信息表](../identity/profile.md)。

## 用 CLI 走同一流程

```bash
export RHOSOCIAL_USER_CONNECTION=myapp.connections.prod_db
rar-user init --skip-existing
rar-user user create --username alice --password secret --email alice@acme.io
rar-user role create --name admin
rar-user role assign --user 1 --role 1
rar-user permission grant --role 1 --resource doc --action read
rar-user check --user 1 --action read --resource doc --explain
```

## 可选模块

需要哪些表，就在 `create_all` 之前 import 哪些模块：

```python
from rhosocial.user.models.identity import profile     # user_infos
from rhosocial.user.models.identity import password     # password_auths
from rhosocial.user.models.identity import federation   # external_identities
from rhosocial.user.models.rbac import groups           # groups + 组继承
from rhosocial.user.models.rbac import rebac            # relation_tuples
from rhosocial.user.models.rbac import audits           # permission_audits
from rhosocial.user import audit                 # audit_log
```

## 异步

每个 helper 都有同名 `_async` 版本；`AsyncPermissionChecker` 的方法都需要
`await`。

```python
from rhosocial.user.identity import create_user_async
from rhosocial.user.rbac import AsyncPermissionChecker

user = await create_user_async("alice", "alice@acme.io")
checker = AsyncPermissionChecker()
assert await checker.can(user, "read", "doc")
```

下一步：[故障排查](troubleshooting.md)。
