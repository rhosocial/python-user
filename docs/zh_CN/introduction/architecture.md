# 架构

`rhosocial.user` 是 **PEP 420 开放命名空间**：没有门面模块；import 一个模块
既暴露它的 API，也注册它的表。

```text
src/rhosocial/user/
├── identity/          users（核心）
│   ├── models.py      User 模型 + 字段声明
│   ├── profile.py     可选：user_infos + helper
│   ├── password.py    可选：password_auths
│   └── federation.py  可选：external_identities
├── rbac/              roles / permissions / user_roles / role_permissions
│   ├── models.py      核心模型 + 字段声明
│   ├── checker.py     PermissionChecker / AsyncPermissionChecker
│   ├── policy.py      export_policy / import_policy
│   ├── groups.py      可选：groups / user_groups / group_roles
│   ├── rebac.py       可选：relation_tuples
│   └── audits.py      可选：permission_audits
├── audit/             可选：audit_log + 事件总线写入器
├── cli/               rar-user
├── events.py          叶子事件总线
├── links.py           可选关系工厂
├── _sources.py        模型注册表
└── schema.py          公共聚合入口
```

## 模型注册

每个模型模块在 import 时注册同步模型；不另设 schema 模块，也没有 per-model
DDL builder。注册表决定 `create_all()` 把哪些模型交给
`rhosocial.activerecord.base.derivation` 构句：

```python
from rhosocial.user.schema import create_all, registered_domains

create_all(backend)                       # 只建已注册的模型
registered_domains()                      # {域: [表名, ...]}
```

可选表只有在 import 对应模块后才存在：

```python
from rhosocial.user.identity import profile     # user_infos
from rhosocial.user.identity import password    # password_auths
from rhosocial.user.identity import federation  # external_identities
from rhosocial.user.rbac import groups          # groups / user_groups / group_roles
from rhosocial.user.rbac import rebac           # relation_tuples
from rhosocial.user.rbac import audits          # permission_audits
from rhosocial.user import audit                # audit_log
```

`create_all(backend, *, sources=None, skip_existing=False)` 建注册集。
`sources` 可替换模型清单；DDL 事实来自模型声明，
`rhosocial.activerecord.base.derivation` 负责变成语句。版本化部署用
`rhosocial.user.migrations` 与 ActiveRecord CLI；需要只拿语句不执行时用
`schema.create_statements(backend, sources=...)`。

## 后端与配置

每个模型通过 `Model.backend()` 取后端。配置一个模型，再把同一个 backend
实例分给其余模型：

```python
from rhosocial.user.identity import User
from rhosocial.user.identity.profile import UserInfo
from rhosocial.user.rbac import Role, Permission, UserRole, RolePermission

User.configure(cfg, SQLiteBackend)
backend = User.backend()
for model in (UserInfo, Role, Permission, UserRole, RolePermission):
    model.__backend__ = backend
```

`User.configure(cfg, BackendClass)` 只是约定的锚点；任何模型都可以当锚点，
只要其余模型拿到同一个 backend。

## 事务边界

本库没有外键，多行不变量由事务保证：

- `create_user()` 先插 `users` 再插 `user_infos`；username 或 email 冲突时
  两者一起回滚。
- `set_password()` 在一个事务里停用旧的活跃行、插入新行。
- `delete_user()` 先删信息表行，再删身份行。

自己的多行写入用 `with backend.transaction():`（同步）或
`async with backend.transaction():`。

## 关系是按需组合的

基础实体不声明任何导航描述符。需要时再组合：

```python
from rhosocial.user.links import user_with_profile
from rhosocial.user.identity import User

LinkedUser = user_with_profile(User)
user = LinkedUser.find_one(1)
user.info().username
```

可用工厂：`user_with_profile`、`user_with_roles`、`user_with_groups`
（需要先 import `groups` 模块）。

下一步：[快速上手](../getting_started/README.md)。
