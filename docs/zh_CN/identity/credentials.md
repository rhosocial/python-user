# 凭据与外部身份

两个模块都是可选的：import 才注册表。

```python
from rhosocial.user.models.identity import password    # password_auths
from rhosocial.user.models.identity import federation  # external_identities
```

## 密码凭据

`password_auths` 保存带版本的 scrypt 哈希：

```text
scrypt$<N>$<r>$<p>$<salt_b64>$<hash_b64>
```

| 函数 | 用途 |
|---|---|
| `set_password(user, password)` | 停用旧的活跃行并插入新行（一个事务） |
| `check_password(user, password)` | 校验活跃凭据 |
| `hash_secret(password)` / `verify_secret(password, encoded)` | 纯函数，不碰数据库 |

```python
from rhosocial.user.models.identity.password import set_password, check_password

set_password(alice, "correct horse battery staple")
check_password(alice, "correct horse battery staple")   # True
check_password(alice, "wrong")                          # False
```

注意：

- 轮换保留历史：旧行被停用而不是删除。
- 算法升级不需要迁移——格式自描述，可以逐行重哈希。
- "每用户一条活跃凭据"由服务层在一个事务里保证。部分唯一索引只在
  PostgreSQL/SQLite 可用，因此 schema 不依赖它。
- 密码**策略**（长度、字符类）属于应用策略；本模块只负责哈希、轮换与校验。

异步孪生：`set_password_async`、`check_password_async`。

## 外部身份

一个外部账号最多映射到一个本地用户，由 `UNIQUE(provider, subject)` 强制。

| 函数 | 用途 |
|---|---|
| `link_external_identity(user, provider, subject, display_name=None)` | 建立链接；重复时抛 `ValueError` |
| `find_user_by_external_identity(provider, subject)` | 解析关联用户 |
| `list_external_identities(user)` | 某个用户的链接 |
| `unlink_external_identity(user, provider, subject)` | 删除匹配链接 |

```python
from rhosocial.user.models.identity.federation import (
    link_external_identity, find_user_by_external_identity,
)

link_external_identity(alice, "github", "alice-gh")
find_user_by_external_identity("github", "alice-gh")     # -> alice
```

只存链接。OAuth 重定向、令牌交换与提供方校验属于应用层。

异步孪生：`link_external_identity_async`、
`find_user_by_external_identity_async` 等。
