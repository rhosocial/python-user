# Testing locally

The test suite defaults to SQLite in memory and needs no external service.

```bash
# Windows PowerShell
$env:PYTHONPATH='src;tests'; .\.venv3.14\Scripts\python.exe -m pytest tests/ -q

# Linux / macOS
PYTHONPATH=src:tests .venv3.14/bin/python -m pytest tests/ -q
```

`PYTHONPATH` must include `tests`, because the fixtures resolve the backend
package and the named connections from there.

## Running against a real database

Connection profiles are **local-only** and never committed: `tests/config/`
is gitignored in this repository and in the backend repositories. The shape
is documented in `tests/config.example.yaml`; copy the profile for the
backend you want into `tests/config/<backend>_scenarios.yaml` and run:

```bash
export USER_TEST_BACKEND=rhosocial.activerecord.backend.impl.postgres
export USER_TEST_CONNECTION=connections.postgres_18
PYTHONPATH=src:tests pytest tests/rbac -q
```

`tests/connections.py` loads every `*_scenarios.yaml` from `tests/config/`
at import time and exposes each scenario as `connections.<scenario>`.
Overrides: `USER_SCENARIOS_CONFIG_DIR` (a directory) or
`USER_SCENARIOS_CONFIG_PATH` (a single file).

If an explicitly requested `USER_TEST_CONNECTION` cannot be resolved, the
fixture **fails** rather than skipping — a suite that skips silently reports
green while running nothing.

## Firebird

- `firebird-driver` needs the native client (`libfbclient2` or equivalent).
- The loader first tries the database path from the scenario file; if the
  server cannot open or create it, it falls back to a per-session database
  under `/tmp` (the local development servers cannot write to
  `/var/lib/firebird/data`).

## Benchmarks

`tests/rbac/test_rbac_benchmark.py` is excluded by the default
`addopts = -m "not benchmark"`; run it explicitly:

```bash
PYTHONPATH=src:tests pytest tests/rbac -m benchmark -s
```

## CI note

The repository workflow runs the same suite against GitHub Actions service
containers (`postgres:18`, `mysql:9.7`, `mariadb:13.0`,
`firebirdsql/firebird:5`) and SQLite. Each server job writes its own scenario
YAML into `tests/config/` at run time — nothing is committed and no secret is
involved.
