# tests/connections.py
"""Named-connection callables built from LOCAL scenario files.

Real connection profiles are **never committed**. They live in
``tests/config/`` (gitignored), in the same shape the python-activerecord
backend repositories use for their own tests:

    # tests/config/postgres_scenarios.yaml
    scenarios:
      postgres_17:
        host: postgres-17.example.internal
        port: 5432
        database: test_db
        username: root
        password: password
        sslmode: verify-full
        sslrootcert: postgres_root.pem

Discovery order:

1. ``USER_SCENARIOS_CONFIG_PATH`` — one YAML file (an explicit override; CI
   instead writes its own scenario file into ``tests/config/``).
2. ``USER_SCENARIOS_CONFIG_DIR`` — directory of ``*_scenarios.yaml`` files.
3. ``tests/config/`` — local development default.

Backend selection: the file name (``mysql_scenarios.yaml`` → MySQL) or an
explicit top-level ``backend:`` key (a backend package FQN), which also lets
one file carry several backends for CI.

Usage::

    USER_TEST_BACKEND=rhosocial.activerecord.backend.impl.postgres
    USER_TEST_CONNECTION=connections.postgres_17

``connections.postgres_17`` resolves through the scenarios loaded at import
time; an unknown name raises a hint pointing at ``tests/config.example.yaml``.
"""

import importlib
import os
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

_CONFIG_DIR = Path(__file__).resolve().parent / "config"

_BACKEND_BY_PREFIX = {
    "sqlite": "rhosocial.activerecord.backend.impl.sqlite",
    "mysql": "rhosocial.activerecord.backend.impl.mysql",
    "mariadb": "rhosocial.activerecord.backend.impl.mariadb",
    "postgres": "rhosocial.activerecord.backend.impl.postgres",
    "firebird": "rhosocial.activerecord.backend.impl.firebird",
}


def sqlite_memory():
    """SQLite in-memory (always available; no local config needed)."""
    from rhosocial.activerecord.backend.impl.sqlite.config import (
        SQLiteConnectionConfig,
    )
    return SQLiteConnectionConfig(database=":memory:")


# --- scenario discovery -------------------------------------------------------

def _scenario_files():
    env_path = os.environ.get("USER_SCENARIOS_CONFIG_PATH")
    if env_path:
        path = Path(env_path)
        if path.exists():
            yield path
        return
    directory = Path(os.environ.get("USER_SCENARIOS_CONFIG_DIR",
                                    str(_CONFIG_DIR)))
    if not directory.is_dir():
        return
    for path in sorted(directory.glob("*_scenarios.yaml")):
        yield path


def _backend_from_filename(path: Path) -> Optional[str]:
    prefix = path.name.split("_", 1)[0]
    return _BACKEND_BY_PREFIX.get(prefix)


def _load_scenarios() -> Dict[str, Tuple[str, Dict[str, Any]]]:
    """Return ``{scenario_name: (backend_fqn, raw_config)}``."""
    try:
        import yaml
    except ImportError:  # pragma: no cover - PyYAML is a dev dependency
        return {}

    scenarios: Dict[str, Tuple[str, Dict[str, Any]]] = {}
    for path in _scenario_files():
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except Exception:
            continue
        default_backend = data.get("backend") or _backend_from_filename(path)
        for name, raw in (data.get("scenarios") or {}).items():
            raw = dict(raw or {})
            backend = raw.pop("backend", None) or default_backend
            if backend:
                scenarios[name] = (backend, raw)
    return scenarios


_SCENARIOS = _load_scenarios()


# --- config construction -----------------------------------------------------

def _config_class(backend_fqn: str):
    segment = backend_fqn.rsplit(".", 1)[-1].lower()
    module = importlib.import_module(f"{backend_fqn}.config")
    candidates = [
        obj for name, obj in vars(module).items()
        if isinstance(obj, type) and name.endswith("ConnectionConfig")
        and name != "ConnectionConfig"
    ]
    for obj in candidates:
        if obj.__name__.lower() == f"{segment}connectionconfig":
            return obj
    if candidates:
        return candidates[0]
    raise RuntimeError(
        f"backend package {backend_fqn} exposes no *ConnectionConfig class")


def _resolve_local_path(value: str) -> str:
    """Resolve a relative cert path against tests/config/ (cwd-independent)."""
    if not value:
        return value
    path = Path(value)
    if path.is_absolute():
        return str(path)
    candidate = _CONFIG_DIR / path.name
    if candidate.exists():
        return str(candidate)
    return str(path.resolve())


# A configured Firebird database is used as-is when the server can open or
# create it (CI service containers can). Local development servers cannot
# create files under /var/lib/firebird/data, and a database left behind by an
# interrupted run keeps stale metadata, so we fall back to one throwaway
# database per test session in /tmp — the same workaround the backend repo uses.
_SESSION_ID = f"{int(time.time())}"


def _firebird_tmp_database(name: str) -> str:
    version = name.replace("firebird_", "") or "x"
    return f"/tmp/python_user_test_{version}_{_SESSION_ID}"


def _ensure_firebird_database(config) -> bool:
    """Open the configured database, creating it if needed. True on success."""
    import firebird.driver as fdb

    dsn = f"inet://{config.host}:{config.port}//" \
          f"{config.database.lstrip('/')}"
    try:
        con = fdb.connect(database=dsn, user=config.username,
                          password=config.password, charset=config.charset)
        con.close()
        return True
    except Exception:
        pass
    try:
        fdb.create_database(
            database=dsn, user=config.username,
            password=config.password, charset=config.charset)
        return True
    except Exception:
        return False


def _build(name: str):
    backend, raw = _SCENARIOS[name]
    kwargs = dict(raw)
    if backend.endswith(".postgres") and kwargs.get("sslrootcert"):
        kwargs["sslrootcert"] = _resolve_local_path(kwargs["sslrootcert"])
    if backend.endswith(".firebird"):
        kwargs.setdefault("autocommit", False)
        kwargs.setdefault("timezone", "UTC")
        kwargs.setdefault("pool_size", 0)
        config_cls = _config_class(backend)
        config = config_cls(**kwargs)
        if _ensure_firebird_database(config):
            return config
        # Local-server fallback: it cannot create under /var/lib/firebird/data.
        kwargs["database"] = _firebird_tmp_database(name)
        config = config_cls(**kwargs)
        _ensure_firebird_database(config)
        return config
    return _config_class(backend)(**kwargs)


def _factory(name: str):
    def connection():
        return _build(name)

    connection.__name__ = name
    connection.__doc__ = f"Scenario {name!r} from local tests/config."
    return connection


for _name in _SCENARIOS:
    globals()[_name] = _factory(_name)


def __getattr__(attr: str):
    if attr in _SCENARIOS:
        return _factory(attr)
    raise AttributeError(
        f"connection scenario {attr!r} is not configured; add it to "
        f"tests/config/<backend>_scenarios.yaml (see tests/config.example.yaml)"
    )


def available_scenarios() -> list:
    """Names of currently loaded scenarios (diagnostics / CLI hints)."""
    return sorted(_SCENARIOS)
