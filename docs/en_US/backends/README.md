# Supported backends

| Backend | Package | Status |
|---|---|---|
| SQLite | built into `rhosocial-activerecord` | first-class: local, embedded, CLI, test default |
| PostgreSQL | `rhosocial-activerecord-postgres` | first-class server backend |
| MySQL 8.0.19+ | `rhosocial-activerecord-mysql` | supported |
| MariaDB 10.6+ | `rhosocial-activerecord-mariadb` | supported |
| Firebird 5/6 | `rhosocial-activerecord-firebird` | best-effort (needs the native client) |

**Not supported:** Oracle, SQL Server (DDL constraint ordering and key-size
limits would force a schema variant) and the analytical engines —
ClickHouse, BigQuery, Snowflake — because they do not enforce unique
constraints, which would silently weaken the RBAC invariants.

## Configure a backend

```python
from rhosocial.activerecord.backend.impl.sqlite.backend import SQLiteBackend
from rhosocial.activerecord.backend.impl.sqlite.config import SQLiteConnectionConfig
from rhosocial.user.identity import User

User.configure(SQLiteConnectionConfig(database="app.db"), SQLiteBackend)
backend = User.backend()
```

For a server backend, install its package and construct its config:

```python
from rhosocial.activerecord.backend.impl.postgres.backend import PostgresBackend
from rhosocial.activerecord.backend.impl.postgres.config import PostgresConnectionConfig

cfg = PostgresConnectionConfig(
    host="db.example.internal", port=5432, database="app",
    username="app", password="...", sslmode="require",
)
User.configure(cfg, PostgresBackend)
```

## Named connections

Core supports named connections; the CLI accepts `USER_CONNECTION=<FQN>`,
where the FQN is a callable returning a `ConnectionConfig`. Under the tests
this is used to load scenario files without hard-coding credentials.

## Practical differences

| Topic | SQLite | PostgreSQL | MySQL / MariaDB | Firebird |
|---|---|---|---|---|
| `UNIQUE(username)` / `UNIQUE(email)` | ✔ | ✔ | ✔ (bounded `VARCHAR`) | ✔ (bounded `VARCHAR`) |
| one active credential per user | service transaction | service transaction | service transaction | service transaction |
| `RETURNING` on insert | ✔ | ✔ | MariaDB only | ✔ |
| partial unique index | ✔ | ✔ | ✘ | ✘ |
| transactional DDL | ✔ | ✔ | ✘ | ✘ |

Two rules follow from the table:

1. **Key columns are bounded.** Anything in a primary key, `UNIQUE` constraint
   or index must be `VarCharType(n)`, never `TextType` — MySQL/MariaDB refuse
   `TEXT` as an index key without a prefix length, and Firebird refuses a
   BLOB entirely. The bundled DDL already follows this.
2. **Multi-row invariants use transactions.** The "one active credential"
   rule and the identity+profile insert are service-layer transactions, not
   partial indexes, so they behave the same on every backend.
