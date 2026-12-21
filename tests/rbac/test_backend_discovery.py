# tests/rbac/test_backend_discovery.py
"""The backend package layout resolves -- and a bad FQN fails loudly.

activerecord 1.0.0.dev30 turned every backend into a PEP 420 namespace
package: classes live in ``<fqn>.backend`` and the connection config in
``<fqn>.config``, while the package root exports nothing. When the resolver
lost sight of them the whole suite skipped, which reads as green. These tests
pin both halves: the packaged layout resolves, and an unresolvable one raises
instead of skipping.
"""

import pytest

from rhosocial.user.app.local.cli._common import DEFAULT_BACKEND, _discover_backend


def test_default_backend_resolves():
    sync_cls, config_cls = _discover_backend(DEFAULT_BACKEND)
    assert sync_cls.__name__ == "SQLiteBackend"
    assert config_cls.__name__ == "SQLiteConnectionConfig"


def test_missing_backend_package_raises():
    with pytest.raises(ImportError):
        _discover_backend(
            "rhosocial.activerecord.backend.impl.no_such_backend")


def test_package_root_is_not_a_backend():
    # The package root no longer re-exports the classes; resolving it as if
    # it did must fail rather than silently fall back.
    with pytest.raises(ImportError):
        _discover_backend("rhosocial.activerecord.backend.impl")
