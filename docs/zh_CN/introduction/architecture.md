# 架构

`rhosocial.user` 是 **PEP 420 开放命名空间**：没有门面模块；import 一个模块
既暴露它的 API，也注册它的表。

```text
src/rhosocial/user/
├── models/            全部 ActiveRecord 定义与其数据逻辑
│   ├── identity/      users（核心）
│   │   ├── models.py      User 模型 + 字段声明
│   │   ├── profile.py     可选：user_infos（username / email / status）
│   │   ├── password.py    可选：password_auths
│   │   ├── federation.py  可选：external_identities
│   │   ├── token.py       可选：local_tokens
│   │   └── deletion.py    可选：删除请求 / 墓碑
│   ├── rbac/          roles / permissions / user_roles / role_permissions
│   │   ├── models.py      核心模型 + 字段声明
│   │   ├── groups.py      可选：groups / user_groups / group_roles
│   │   ├── rebac.py       可选：relation_tuples
│   │   └── audits.py      可选：permission_audits
│   ├── audit/         可选：audit_log
│   ├── integration/   可选：directory_deletions + app_* 投影表
│   ├── links.py       可选关系工厂
│   └── impl/
│       └── postgres/  唯一受支持后端（第二个厂商是兄弟包）
│           ├── ddl.py         声明 → 该方言的类型化语句
│           ├── schema.py      DDL 命名查询 + create_all / drop_all
│           └── migration.py   有序版本 v001–v004
├── identity/          契约层：本地会话编解码、可挂载登录面
├── rbac/              决策引擎：checker / policy / defaults
├── audit/             事件订阅（写入 models/audit 的 audit_log）
├── integration/       快照契约（directory.py）+ HTTP 客户端
├── events.py          叶子事件总线
└── _sources.py        模型注册表
```

```text
apps/user_app/src/rhosocial/user_app/  参考应用
├── profile.py         重新导出 rhosocial.user.models.identity.profile
├── links.py           user_with_profile
├── migrations.py      应用表迁移
└── cli/               rar-user（应用组合根）
```

## 模型关系

表按注册它们的域分组。实线是库提供辅助方法的导航关系；虚线是由应用解析的
逻辑关联（ReBAC 主体、审计操作者）。**任何一条边都不是数据库外键**——schema
不声明外键，删除顺序与跨表不变量都由事务保证（见
[事务边界](#事务边界)）。

```mermaid
flowchart LR
    subgraph ID_CORE["identity · 核心"]
        users["users<br/>id, created_at, updated_at"]
    end

    subgraph ID_OPT["identity · 可选"]
        user_infos["user_infos<br/>user_id PK/UK"]
        password_auths["password_auths<br/>user_id"]
        external_identities["external_identities<br/>user_id, (provider, subject) UK"]
    end

    subgraph RBAC_CORE["rbac · 核心"]
        roles["roles<br/>name UK"]
        permissions["permissions<br/>name UK"]
        user_roles["user_roles<br/>(user_id, role_id) PK"]
        role_permissions["role_permissions<br/>(role_id, permission_id) PK"]
    end

    subgraph RBAC_OPT["rbac · 可选"]
        groups["groups<br/>name UK, parent_id → self"]
        user_groups["user_groups<br/>(user_id, group_id) PK"]
        group_roles["group_roles<br/>(group_id, role_id) PK"]
        relation_tuples["relation_tuples<br/>5 列复合 PK"]
        permission_audits["permission_audits<br/>user_id（可空）"]
    end

    subgraph AUDIT_OPT["audit · 可选"]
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

可选表只有在导入对应模块后才出现，见[模型注册](#模型注册)。

## 模型注册

每个模型模块在 import 时注册同步模型；不另设 schema 模块，也没有 per-model
DDL builder。注册表决定 `create_all()` 把哪些模型交给
`rhosocial.activerecord.base.derivation` 构句：

```python
from rhosocial.user.models.impl.postgres.schema import create_all, registered_domains

create_all(backend)                       # 只建已注册的模型
registered_domains()                      # {域: [表名, ...]}
```

可选表只有在 import 对应模块后才存在：

```python
from rhosocial.user.models.identity import profile     # user_infos
from rhosocial.user.models.identity import password    # password_auths
from rhosocial.user.models.identity import federation  # external_identities
from rhosocial.user.models.rbac import groups          # groups / user_groups / group_roles
from rhosocial.user.models.rbac import rebac           # relation_tuples
from rhosocial.user.models.rbac import audits          # permission_audits
from rhosocial.user import audit                # audit_log
```

`create_all(backend, *, sources=None, skip_existing=False)` 建注册集。
`sources` 可替换模型清单；DDL 事实来自模型声明，
`rhosocial.activerecord.base.derivation` 负责变成语句。版本化部署用
`rhosocial.user.models.impl.postgres.migration` 与 ActiveRecord CLI；需要只拿语句不执行时用
`schema.create_statements(backend, sources=...)`。

## 后端与配置

每个模型通过 `Model.backend()` 取后端。配置一个模型，再把同一个 backend
实例分给其余模型：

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

`User.configure(cfg, BackendClass)` 只是约定的锚点；任何模型都可以当锚点，
只要其余模型拿到同一个 backend。PostgreSQL 是唯一受支持的后端。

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
from rhosocial.user_app.links import user_with_profile
from rhosocial.user.identity import User

LinkedUser = user_with_profile(User)
user = LinkedUser.find_one(1)
user.info().username
```

可用工厂：`user_with_profile`、`user_with_roles`、`user_with_groups`
（需要先 import `groups` 模块）。

下一步：[快速上手](../getting_started/README.md)。
