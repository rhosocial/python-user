# Installation

## Requirements

- Python >= 3.8
- `rhosocial-activerecord` from the `release/v1.0.0.dev30` branch (git-pinned
  in `pyproject.toml`; no PyPI release is used yet)
- A backend package (also available as extras — see below):

| Backend | Package | Driver |
|---|---|---|
| SQLite | built into `rhosocial-activerecord` | `sqlite3` (stdlib) |
| PostgreSQL | `rhosocial-activerecord-postgres` | `psycopg[binary]` |
| MySQL | `rhosocial-activerecord-mysql` | `mysql-connector-python` |
| MariaDB | `rhosocial-activerecord-mariadb` | `mariadb` |
| Firebird | `rhosocial-activerecord-firebird` | `firebird-driver` + client library |

## Install from source

The core ORM is pinned to a git branch, so install it first (or let
`pip install -e .` resolve the direct URL declared in `pyproject.toml`):

```bash
pip install "rhosocial-activerecord @ git+https://github.com/rhosocial/python-activerecord.git@release/v1.0.0.dev30"
pip install -e .
```

Add a backend with an extra:

```bash
pip install -e ".[postgres]"        # or mysql / mariadb / firebird
pip install -e ".[all-backends]"    # all six backends
```

## Install for development

From a checkout, use the same release refs that `pyproject.toml` and
`.github/workflows/test.yml` pin, so edits are picked up immediately:

```bash
pip install -e ../python-activerecord                 # release/v1.0.0.dev30
pip install -e ../python-activerecord-postgres        # optional
pip install -e ".[dev]"
```

## Optional extras in this project

| Extra | Installs |
|---|---|
| `dev` | `pytest`, `pytest-asyncio`, `aiosqlite`, `pyyaml`, `ruff`, `mypy`, `black` |
| `mysql` | `rhosocial-activerecord-mysql` @ `release/v1.0.0.dev20` |
| `mariadb` | `rhosocial-activerecord-mariadb` @ `release/v1.0.0.dev3` |
| `postgres` | `rhosocial-activerecord-postgres` @ `release/v1.0.0.dev17` |
| `firebird` | `rhosocial-activerecord-firebird` @ `release/v1.0.0.dev2` |
| `sqlserver` | `rhosocial-activerecord-sqlserver` @ `release/v1.0.0.dev3` |
| `oracle` | `rhosocial-activerecord-oracle` @ `release/v1.0.0.dev3` |
| `all-backends` | all six of the above |

Example: `pip install -e ".[postgres,mysql]"`. SQL Server and Oracle are
installable but remain out of scope for schema/migration tests. Password
hashing uses the standard library (`hashlib.scrypt`).

## Verify the installation

```python
import rhosocial.activerecord as ar
import rhosocial.user.identity as identity
print(list(ar.__path__))               # editable install points at the source tree
print(identity.User.table_name())      # "users"
```

Next: [Quick Start](quick_start.md).
