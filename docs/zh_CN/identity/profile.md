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

## 替换建表

在模型上声明列，并把它作为 source 传给 `create_all`；`base.derivation`
按声明建表，不需要 builder 函数：

```python
from typing import Annotated, Optional

from rhosocial.activerecord.base import UseConstraint, UseSqlType
from rhosocial.activerecord.backend.expression import ColumnUniqueConstraint
from rhosocial.activerecord.backend.expression.types import (
    IntegerType, TextType, VarCharType,
)
from rhosocial.user.identity.models import User
from rhosocial.user.identity.profile import UserInfo


class AppUserInfo(UserInfo):
    @classmethod
    def table_name(cls):
        return "app_user_infos"

    user_id: Annotated[int, UseSqlType(IntegerType())]
    # 唯一列必须是有界 VARCHAR，不能用 TEXT
    username: Annotated[
        str,
        UseSqlType(VarCharType(length=128)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    email: Annotated[
        str,
        UseSqlType(VarCharType(length=255)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    phone: Annotated[str, UseSqlType(VarCharType(length=64))]
    display_name: Annotated[Optional[str], UseSqlType(TextType())] = None


create_all(backend, sources=[User, AppUserInfo])
```

`sources` 就是精确的模型集合；不包含 `UserInfo`，因此不会建 `user_infos`。

## 为什么两张表

`users` 回答"这是哪个用户"；`user_infos` 保存属性。拆开让身份行保持很小，
并允许部署增删或替换属性集而不动 `users`。
