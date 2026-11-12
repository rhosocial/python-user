# Installation

## Requirements

- Python >= 3.8
- `rhosocial-activerecord >= 1.0.0.dev30`
- A backend package:

| Backend | Package | Driver |
|---|---|---|
| SQLite | built into `rhosocial-activerecord` | `sqlite3` (stdlib) |
| PostgreSQL | `rhosocial-activerecord-postgres` | `psycopg[binary]` |
| MySQL | `rhosocial-activerecord-mysql` | `mysql-connector-python` |
| MariaDB | `rhosocial-activerecord-mariadb` | `mariadb` |
| Firebird | `rhosocial-activerecord-firebird` | `firebird-driver` + client library |

## Install from PyPI

```bash
pip install rhosocial-user
pip install rhosocial-activerecord-postgres   # or the backend you use
```

## Install for development

From a checkout, with the core library and a backend installed from local
paths so edits are picked up immediately:

```bash
pip install -e ../python-activerecord
pip install -e ../python-activerecord-postgres   # optional
pip install -e ".[dev]"
```

## Optional extras in this project

`[dev]` installs `pytest`, `pytest-asyncio`, `aiosqlite`, `pyyaml`, `ruff`,
`mypy` and `black`. The library itself has no extra dependency beyond the
core ORM; password hashing uses the standard library (`hashlib.scrypt`).

## Verify the installation

```python
import rhosocial.activerecord as ar
import rhosocial.user.identity as identity
print(list(ar.__path__))               # editable install points at the source tree
print(identity.User.table_name())      # "users"
```

Next: [Quick Start](quick_start.md).
