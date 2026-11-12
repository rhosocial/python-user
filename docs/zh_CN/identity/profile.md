# 示例信息表

`user_infos` 是示例，不是核心。它每用户一行，包含：

- `user_id` — 主键，**非**自增；
- `username` — `UNIQUE`；
- `email` — `UNIQUE`；
- `display_name`、`status` — 可选/有默认值；
- `created_at`、`updated_at`。

## Helper

| 同步 | 异步 | 用途 |
|---|---|---|
| `create_user(username, email, display_name=None, status="active")` | `create_user_async(...)` | 在一个事务里插入 `users` + `user_infos` |
| `find_by_username(name, model=UserInfo)` | `find_by_username_async(...)` | 按 username 查找用户 |
| `find_by_email(email, model=UserInfo)` | `find_by_email_async(...)` | 按 email 查找用户 |
| `user_info(user, model=UserInfo)` | `user_info_async(...)` | 读取信息表行 |
| `update_identity(user, username=..., email=..., display_name=..., status=...)` | `update_identity_async(...)` | 更新信息表属性 |
| `delete_user(user)` | `delete_user_async(...)` | 先删信息行，再删身份行 |

唯一性冲突会抛后端的 `IntegrityError`；整个创建会回滚，失败尝试不会留下
`users` 行。

## 用自己的模型替换

定义同键形状的模型，并传给 helper：

```python
from typing import Optional

from rhosocial.activerecord.model import ActiveRecord
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.field import DefaultTimestampMixin


class AppUserInfo(DefaultTimestampMixin, ActiveRecord):
    @classmethod
    def table_name(cls):
        return "app_user_infos"

    @classmethod
    def primary_key(cls):
        return "user_id"

    @classmethod
    def pk_auto_generated(cls):
        return False

    user_id: int
    username: str
    email: str
    phone: str
    display_name: Optional[str] = None

    c = FieldProxy()
```

```python
from rhosocial.user.identity.profile import create_user, find_by_username

alice = create_user("alice", "alice@acme.io",
                    display_name="Alice", model=AppUserInfo)
find_by_username("alice", model=AppUserInfo)
```

## 替换建表 DDL

通过同一个注册表建表，并跳过自带那张：

```python
from rhosocial.activerecord.backend.expression import ColumnDefinition
from rhosocial.activerecord.backend.expression.types import (
    IntegerType, TextType, TimestampType, VarCharType,
)
from rhosocial.user._ddl import create_table, pk, not_null, unique


def build_app_user_infos(dialect, table_name="app_user_infos"):
    return create_table(dialect, table_name, [
        ColumnDefinition(dialect, "user_id", IntegerType(dialect),
                         constraints=pk(dialect, auto_increment=False)),
        # 唯一列必须是有界 VARCHAR，不能用 TEXT
        ColumnDefinition(dialect, "username", VarCharType(dialect, 128),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "email", VarCharType(dialect, 255),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "phone", VarCharType(dialect, 64),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "display_name", TextType(dialect)),
        ColumnDefinition(dialect, "created_at", TimestampType(dialect)),
        ColumnDefinition(dialect, "updated_at", TimestampType(dialect)),
    ], table_constraints=[
        unique(dialect, "username"),
        unique(dialect, "email"),
    ])


create_all(backend,
           skip=["user_infos"],
           extra_builders={"app_user_infos": build_app_user_infos})
```

## 为什么两张表

`users` 回答"这是哪个用户"；`user_infos` 保存属性。拆开让身份行保持很小，
并允许部署增删或替换属性集而不动 `users`。
