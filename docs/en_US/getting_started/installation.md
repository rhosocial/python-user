# Installation

## Requirements

- Python >= 3.8
- `rhosocial-activerecord` from the `release/v1.0.0.dev30` branch (git-pinned
  in `pyproject.toml`; no PyPI release is used yet)
- The PostgreSQL backend package, also available as an extra (see below):

| Backend | Package | Driver |
|---|---|---|
| PostgreSQL | `rhosocial-activerecord-postgres` | `psycopg[binary]` |

PostgreSQL is the only supported backend. SQLite ships with
`rhosocial-activerecord` and is used by the pure-logic test suite only; it is
not a deployment target.

## Install from source

The core ORM is pinned to a git branch, so install it first (or let
`pip install -e .` resolve the direct URL declared in `pyproject.toml`):

```bash
pip install "rhosocial-activerecord @ git+https://github.com/rhosocial/python-activerecord.git@release/v1.0.0.dev30"
pip install -e .
```

Add the backend with its extra:

```bash
pip install -e ".[postgres]"
```

## Install for development

From a checkout, use the same release refs that `pyproject.toml` and
`.github/workflows/test.yml` pin, so edits are picked up immediately:

```bash
pip install -e ../python-activerecord                 # release/v1.0.0.dev30
pip install -e ../python-activerecord-postgres        # the only backend extra
pip install -e ".[dev]"
```

## Optional extras in this project

| Extra | Installs |
|---|---|
| `dev` | `pytest`, `pytest-asyncio`, `aiosqlite`, `pyyaml`, `ruff`, `mypy`, `black` |
| `app` | `rhosocial-agentplane`, `fastapi`, `jinja2`, `uvicorn` |
| `postgres` | `rhosocial-activerecord-postgres` @ `release/v1.0.0.dev17` |

`aiosqlite` stays in `dev` because the pure-logic suite runs on SQLite in
memory. Password hashing uses the standard library (`hashlib.scrypt`).

## Verify the installation

```python
import rhosocial.activerecord as ar
import rhosocial.user.identity as identity
print(list(ar.__path__))               # editable install points at the source tree
print(identity.User.table_name())      # "users"
```

Next: [Quick Start](quick_start.md).
