# Supported backends

PostgreSQL is the only supported backend: it is the deployment target and the
only backend the suite runs against in CI (PostgreSQL 18).

| Backend | Package | Status |
|---|---|---|
| PostgreSQL | `rhosocial-activerecord-postgres` | supported — the deployment backend |
| SQLite | built into `rhosocial-activerecord` | test fixture only (in-memory, pure-logic suite) |

**Not supported:** MySQL, MariaDB, Firebird, Oracle, SQL Server and the
analytical engines (ClickHouse, BigQuery, Snowflake). Each additional engine
would need its own schema variant, and the analytical engines do not enforce
unique constraints, which would silently weaken the RBAC invariants.

## Configure the backend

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

Install the package through the matching extra:
`pip install -e ".[postgres]"`.

## Named connections

Core supports named connections; the CLI accepts `RHOSOCIAL_USER_CONNECTION=<FQN>`,
where the FQN is a callable returning a `ConnectionConfig`. Under the tests
this is used to load scenario files without hard-coding credentials.

## Two rules the schema follows

1. **Key columns are bounded.** The bundled DDL declares every column in a
   primary key, `UNIQUE` constraint or index as `VarCharType(n)`, never
   `TextType`. Keep that when you add your own tables.
2. **Multi-row invariants use transactions.** The "one active credential"
   rule and the identity+profile insert are service-layer transactions, not
   partial indexes, so they do not depend on a backend feature.
