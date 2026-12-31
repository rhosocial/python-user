# tests/rhosocial/activerecord_test/rbac/test_rbac_benchmark.py
"""RBAC decision-latency benchmark (opt-in via `-m benchmark`).

Measures `PermissionChecker.can()` over a populated store. Excluded from the
default run by `addopts = -m "not benchmark"`; run explicitly:

    PYTHONPATH=src pytest tests/ -m benchmark -s
"""

import time

import pytest

from rhosocial.user.models.rbac.models import (
    Role, Permission, UserRole, RolePermission,
)
from rhosocial.user.rbac.checker import PermissionChecker

from helpers import make_user

pytestmark = pytest.mark.benchmark


@pytest.mark.benchmark
def test_can_latency_at_scale(sync_db):
    n_users, n_roles, n_perms = 10, 100, 1000

    roles = []
    for i in range(n_roles):
        r = Role(name=f"role_{i}")
        r.save()
        roles.append(r)

    for i in range(n_perms):
        p = Permission(name=f"perm_{i}", resource=f"res_{i % 50}",
                       action=f"act_{i % 20}")
        p.save()
        RolePermission(
            role_id=roles[i % n_roles].id, permission_id=p.id).save()

    users = []
    for i in range(n_users):
        u = make_user(f"user_{i}")
        users.append(u)
        UserRole(user_id=u.id, role_id=roles[i % n_roles].id).save()

    checker = PermissionChecker()
    u = users[0]

    start = time.perf_counter()
    cold = checker.can(u, "act_0", "res_0")
    cold_ms = (time.perf_counter() - start) * 1000

    start = time.perf_counter()
    for _ in range(1000):
        assert checker.can(u, "act_0", "res_0") == cold
    warm_us = (time.perf_counter() - start) / 1000 * 1e6

    print(
        f"\n[rbac-benchmark] users={n_users} roles={n_roles} perms={n_perms} "
        f"cold_decision={cold_ms:.2f}ms warm_cache={warm_us:.1f}us"
    )
