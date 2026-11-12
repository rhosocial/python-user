# 故障排查

## `DatabaseError: No backend configured`

模型在拿到 backend 之前就被使用了。配置一个模型并共享实例：

```python
User.configure(cfg, BackendClass)
backend = User.backend()
UserInfo.__backend__ = backend     # 以及其它要查询的模型
```

CLI 会为它管理的模型自动完成这一步；库的使用者需要为进程内每个模型类设置。

## 用户名或邮箱重复时抛完整性错误

这是设计使然：`user_infos` 上 `username` / `email` 是 `UNIQUE`，
`create_user()` 的两条插入在同一个事务里，冲突时整体回滚，不会留下半条记录。
捕获 `rhosocial.activerecord.backend.errors.IntegrityError`，转成你的 API
的"用户名已占用"即可。

如果替换信息表，务必保留这两个 `UNIQUE` 约束——数据库是唯一能阻止两次并发
插入抢到同一个 username 或 email 的东西。

## `user_infos` 表不存在

`user_infos` 只有 import `rhosocial.user.identity.profile` 时才存在。
如果只 import 了 `rhosocial.user.identity`，就只有 `users`。
请在使用到的模块 import 之后再调用 `create_all()`。

## 可选表不存在（`groups`、`relation_tuples` 等）

可选模块按需注册，`create_all()` 之前 import 它们：

```python
from rhosocial.user.rbac import groups, rebac, audits
from rhosocial.user import audit
```

## 刚赋完角色 `checker.can(...)` 仍返回 `False`

判定结果会缓存 `ttl_seconds`（默认 60 秒）。角色/权限变更后调用
`checker.invalidate(user_id)`，或创建更短 TTL 的 checker。

## `RuntimeError: relation tuples are not available`

使用了 ReBAC 但没有 import `rhosocial.user.rbac.rebac`，或模型没有绑定 backend。
import 模块并设置 `RelationTuple.__backend__`。

## CLI 报 `FQN ... required`

CLI 需要后端或命名连接：

```bash
export USER_BACKEND=rhosocial.activerecord.backend.impl.sqlite
# 或：export USER_CONNECTION=myapp.connections.prod_db
```

非 SQLite 后端还需要 `--connection`（CLI 不会凭空生成主机与凭据）。

## MySQL/MariaDB：自建表时报 "TEXT column used in key"

参与主键、`UNIQUE` 约束或索引的列必须有界（`VarCharType(n)`），
不能用 `TextType`。内置表已遵守；自建 DDL 也要遵守。

## Firebird：`The location of Firebird Client Library could not be determined`

`firebird-driver` 需要原生客户端（`fbclient`）。安装 `libfbclient2`
（Debian/Ubuntu）或对应系统的 Firebird 客户端包。
