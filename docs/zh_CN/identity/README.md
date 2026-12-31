# 身份

`rhosocial.user.identity` 提供用户行。核心只注册一张表；这个包的其余部分是
可选的，import 才注册。

## 核心模型

| 模型 | 表 | 字段 |
|---|---|---|
| `User` / `AsyncUser` | `users` | `id`、`created_at`、`updated_at` |

只需要区分用户的部署，用这张表就够了。

## 可选信息表

`user_infos` 是库的可选信息表模块：username、email、display_name、status。
它是可选的；import 该模块即可注册表并使用 helper：

```python
from rhosocial.user.identity import User
from rhosocial.user.models.identity.profile import (
    UserInfo, create_user, find_by_username, user_info,
)

alice = create_user("alice", "alice@acme.io", display_name="Alice")
find_by_username("alice").id == alice.id
user_info(alice).status
```

`username` 与 `email` 是唯一标识；`status` 由本地会话与令牌校验器读取，`disabled`
会立即拒绝该账号的所有既有凭据。参考应用通过 `rhosocial.user_app.profile` 复用同一
模块。helper 列表与替换方式见[可选信息表](profile.md)。

## 可选模块

```python
from rhosocial.user.models.identity import password    # password_auths
from rhosocial.user.models.identity import federation  # external_identities
```

- `password_auths` 保存带版本的 scrypt 哈希；轮换会追加新的活跃行并停用旧行。
- `external_identities` 把 `(provider, subject)` 映射到一个用户，由
  `UNIQUE(provider, subject)` 强制。

两者见[凭据与外部身份](credentials.md)。

## 关系按需组合

基础模型不声明导航描述符。需要时再组合：

```python
from rhosocial.user_app.links import user_with_profile
from rhosocial.user.identity import User

LinkedUser = user_with_profile(User)
user = LinkedUser.find_one(alice.id)
user.info().username          # "alice"
```

## ??????

?????????????????

```bash
rar-user sample seed
```

?????????????????????????????????
??[??????](sample-organization.md)?
