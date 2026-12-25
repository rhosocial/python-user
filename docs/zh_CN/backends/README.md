# 支持的后端

PostgreSQL 是唯一受支持的后端：它是部署目标，也是 CI 中唯一跑测的后端
（PostgreSQL 18）。

| 后端 | 包 | 状态 |
|---|---|---|
| PostgreSQL | `rhosocial-activerecord-postgres` | 支持——部署后端 |
| SQLite | `rhosocial-activerecord` 内置 | 仅测试夹具（内存库，纯逻辑套件） |

**不支持**：MySQL、MariaDB、Firebird、Oracle、SQL Server，以及分析型引擎
ClickHouse / BigQuery / Snowflake。每多一个引擎就要维护一套 schema 变体，
而分析型引擎不强制唯一约束，会让 RBAC 不变量悄悄失效。

## 配置后端

```python
from rhosocial.activerecord.backend.impl.postgres.backend import PostgresBackend
from rhosocial.activerecord.backend.impl.postgres.config import (
    PostgresConnectionConfig,
)
from rhosocial.user.identity import User

cfg = PostgresConnectionConfig(
    host="localhost", port=5432, database="app",
    username="app", password="<password>", sslmode="prefer",
)
User.configure(cfg, PostgresBackend)
backend = User.backend()
```

通过对应的 extra 安装：`pip install -e ".[postgres]"`。

## 命名连接

核心支持命名连接；CLI 接受 `RHOSOCIAL_USER_CONNECTION=<FQN>`，FQN 是一个返回
`ConnectionConfig` 的可调用对象。测试套件用它加载 scenario 文件，避免硬编码凭据。

## schema 遵守的两条规则

1. **键列必须有界。** 内置 DDL 把参与主键、`UNIQUE` 约束或索引的列一律声明为
   `VarCharType(n)`，不用 `TextType`；自建表时请保持同样的写法。
2. **多行不变量用事务。** "每用户一条活跃凭据"与"身份+信息表插入"都是
   服务层事务，而不是部分索引，因此不依赖具体后端特性。
