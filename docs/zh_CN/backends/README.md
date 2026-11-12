# 支持的后端

| 后端 | 包 | 状态 |
|---|---|---|
| SQLite | `rhosocial-activerecord` 内置 | 一等公民：本地、嵌入、CLI、测试默认 |
| PostgreSQL | `rhosocial-activerecord-postgres` | 一等公民服务器后端 |
| MySQL 8.0.19+ | `rhosocial-activerecord-mysql` | 支持 |
| MariaDB 10.6+ | `rhosocial-activerecord-mariadb` | 支持 |
| Firebird 5/6 | `rhosocial-activerecord-firebird` | 尽力而为（需要原生客户端） |

**不支持**：Oracle、SQL Server（DDL 约束顺序与键长限制会逼出每后端一套
schema 变体），以及分析型引擎 ClickHouse / BigQuery / Snowflake
（它们不强制唯一约束，会让 RBAC 不变量悄悄失效）。

## 配置后端

```python
from rhosocial.activerecord.backend.impl.sqlite.backend import SQLiteBackend
from rhosocial.activerecord.backend.impl.sqlite.config import SQLiteConnectionConfig
from rhosocial.user.identity import User

User.configure(SQLiteConnectionConfig(database="app.db"), SQLiteBackend)
backend = User.backend()
```

服务器后端先安装对应包，再构造配置：

```python
from rhosocial.activerecord.backend.impl.postgres.backend import PostgresBackend
from rhosocial.activerecord.backend.impl.postgres.config import PostgresConnectionConfig

cfg = PostgresConnectionConfig(
    host="db.example.internal", port=5432, database="app",
    username="app", password="...", sslmode="require",
)
User.configure(cfg, PostgresBackend)
```

## 命名连接

核心支持命名连接；CLI 接受 `USER_CONNECTION=<FQN>`，FQN 是一个返回
`ConnectionConfig` 的可调用对象。测试套件用它加载 scenario 文件，避免硬编码凭据。

## 实际差异

| 主题 | SQLite | PostgreSQL | MySQL / MariaDB | Firebird |
|---|---|---|---|---|
| `UNIQUE(username)` / `UNIQUE(email)` | ✔ | ✔ | ✔（有界 `VARCHAR`） | ✔（有界 `VARCHAR`） |
| 每用户一条活跃凭据 | 服务层事务 | 服务层事务 | 服务层事务 | 服务层事务 |
| 插入后 `RETURNING` | ✔ | ✔ | 仅 MariaDB | ✔ |
| 部分唯一索引 | ✔ | ✔ | ✘ | ✘ |
| DDL 事务性 | ✔ | ✔ | ✘ | ✘ |

由此得出两条规则：

1. **键列必须有界。** 参与主键、`UNIQUE` 或索引的列必须是
   `VarCharType(n)`，不能用 `TextType`——MySQL/MariaDB 不接受无前缀长度的
   `TEXT` 作为键，Firebird 完全不接受 BLOB。内置 DDL 已遵守。
2. **多行不变量用事务。** "每用户一条活跃凭据"与"身份+信息表插入"都是
   服务层事务，而不是部分索引，因此在所有后端行为一致。
