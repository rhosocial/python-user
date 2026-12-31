# 可选信息表

`user_infos` 是库的可选信息表模块（`rhosocial.user.models.identity.profile`）：每用户一行，包含：

- `user_id` — 主键，**非**自增，外键指向 `users.id`（`CASCADE`），资料随账户一起删除；
- `username` — `UNIQUE`；
- `email` — `UNIQUE`；
- `display_name`、`status` — 可选/有默认值，另有 `status` 索引（账号状态源读这一列）；
- `created_at`、`updated_at`。

“可选”指 import 即采用：没有被应用（或复用它模块的参考应用）import 时就不会建这张表。
参考应用的 `rhosocial.user_app.profile` 是同一张表与同一批 helper 的兼容入口，两条 import
路径落到同一份定义。

`status` 决定账号是否停用：`rhosocial.user.identity.session` 在每次校验会话与令牌时都重读
该列，因此 `disabled` 会立即让所有已发出的 cookie 与令牌失效。

## 账号状态源

`rhosocial.user.identity.session.UserAccountSource` / `AsyncUserAccountSource`
每次读 `users.session_epoch` 与信息行，回答“这个账号现在能不能用”。**默认要求存在信息行**：
没有 `user_infos` 行时报告 `NO_PROFILE_STATUS`（`no_profile`），任何校验器都不接受该状态，
因此登录、会话与令牌一律拒绝。确实不维护信息行的部署需要显式退出：

```python
from rhosocial.user.models.identity.profile import AsyncUserInfo
from rhosocial.user.identity.session import AsyncUserAccountSource

# 默认：要求信息行，缺行即视为不可用
accounts = AsyncUserAccountSource(status_model=AsyncUserInfo)

# 允许个别账号没有信息行（例如从别处投影进来的账号）
accounts = AsyncUserAccountSource(status_model=AsyncUserInfo, require_profile=False)

# 整个部署没有信息表，账号状态另有来源
accounts = AsyncUserAccountSource(require_profile=False)
```

保持默认 `require_profile=True` 又不给 `status_model` 会在构造时直接报错：没有信息表可要求。

`status` 的默认值也进入 DDL（`DEFAULT 'active'`），因此省略该列的裸 `INSERT` 或回填与 ORM
写入落在同一状态。

该表属于 identity DDL 组，因此早于本模块存在的数据库需要再应用一次：`rar-user init --skip-existing`
是幂等的，只补建缺失的表。

## Helper

```python
from rhosocial.user.models.identity.profile import UserInfo, create_user

alice = create_user("alice", "alice@acme.io", display_name="Alice")
```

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
from rhosocial.user.models.identity.profile import create_user, find_by_username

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
from rhosocial.user.models.identity.models import User
from rhosocial.user.models.identity.profile import UserInfo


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

`users` 回答“这是哪个用户”；`user_infos` 保存属性。拆开让身份行保持很小，
并允许部署增删或替换属性集而不动 `users`。

## 身份锚点旁边还能放哪些信息

锚点始终只有 `id` 与时间戳。下面这些都属于以 `user_id` 为键的应用表；这是一份可选项清单，不是要照搬的表结构。

| 字段 | 典型形态 | 放在哪里 | 说明 |
|---|---|---|---|
| `username` | 有界 `VARCHAR`，唯一 | profile | 登录名；也可由 IdP 持有 |
| `email` | 有界 `VARCHAR`，唯一 | profile | 旁边保存验证标记 |
| `email_verified` | `BOOLEAN` | profile | 不能从地址本身推断 |
| `display_name` | `VARCHAR` / `TEXT` | profile | 界面展示名 |
| `avatar_url` | `TEXT` | profile | 存 URL，不存图片字节 |
| `phone` | `VARCHAR` | profile | 可选联系方式，默认不作为登录标识 |
| `status` | `VARCHAR(16)` | profile | `active` / `disabled`，决定是否允许登录 |
| `given_name`、`family_name` | `VARCHAR` | profile | 业务需要拆分姓名时使用 |
| `locale` | BCP 47 标签 | preferences | 规范代码，不是翻译后的名称 |
| `timezone` | IANA 名称 | preferences | 如 `Asia/Shanghai` |
| `currency` | ISO 4217 代码 | preferences | 如 `CNY` |
| `theme`、`notifications_*` | 枚举 / 布尔 | preferences | 展示与通知偏好 |
| `job_title`、`department`、`employee_no` | `VARCHAR` | 组织资料 | 可能按租户隔离，调岗后会变 |
| `legal_name`、`date_of_birth`、`address`、`national_id` | 类型列或 JSON | 敏感资料 | 单独建表，配访问控制、同意与保留策略 |
| `last_login_at`、`last_seen_at` | UTC 时间戳 | 活动 / 审计 | 从会话或审计事件推导，不是资料事实 |
| `provider`、`subject` | `VARCHAR` | `external_identities` | `(provider, subject)` 唯一 |
| 密码哈希 | 凭据格式 | `password_auths` | 外部 IdP 持有凭据时不使用 |
| 角色、组、权限 | 关系行 | RBAC 表 | 绝不做成用户表的列 |

判断原则：

- 它回答“这是哪个用户”，才可能是资料上的标识；只描述用户，就不要放进 `users`。
- 大多数用户都为空，说明它是资料，不是锚点列。
- 有隐私或保留义务的字段单独建表，访问、导出、删除才能分别处理。
- 偏好只存规范代码，翻译与格式化留给表现层。
- 它回答“发生过什么”，就记成审计或活动事件，不要写成可变的资料状态。

应用可以这样给参考资料表加字段：

```python
class AppUserInfo(UserInfo):
    @classmethod
    def table_name(cls):
        return "app_user_infos"

    phone: Annotated[Optional[str], UseSqlType(VarCharType(length=64))] = None
    avatar_url: Annotated[Optional[str], UseSqlType(TextType())] = None
    job_title: Annotated[Optional[str], UseSqlType(VarCharType(length=128))] = None
```

再像参考应用的 `AppUser.info` 那样，用 `HasOne` 把它挂到派生用户模型上。
