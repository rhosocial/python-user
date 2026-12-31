# tests/rbac/test_epoch.py
"""One shared RBAC version for cross-process freshness checks."""

from rhosocial.user.models.identity.models import User
from rhosocial.user.models.rbac.models import Role
from rhosocial.user_app.epoch import bump_epoch, read_epoch
from rhosocial.user_app.management import assign_role


def test_bump_is_monotonic(sync_db):
    assert read_epoch() == 0
    assert bump_epoch() == 1
    assert bump_epoch() == 2
    assert read_epoch() == 2


def test_a_management_mutation_bumps_the_epoch(sync_db):
    user = User()
    user.save()
    role = Role(name="epoch-role")
    role.save()
    before = read_epoch()

    assign_role(user.id, role.id)

    assert read_epoch() > before
