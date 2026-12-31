# tests/rhosocial/activerecord_test/rbac/test_rbac_abac.py
"""Sync ABAC-condition + decision-audit tests.

Mirrored by test_rbac_abac_async.py.
"""

from rhosocial.user.rbac.checker import PermissionChecker, eval_condition
from rhosocial.user.models.rbac.audits import PermissionAudit

from helpers import make_user, make_role, grant, assign


def _setup(sync_db):
    u = make_user("alice")
    r = make_role("editor")
    assign(u, r)
    return r, u


class TestSyncABAC:

    def test_condition_eq_allows_matching_attrs(self, sync_db):
        r, u = _setup(sync_db)
        grant(r, "doc", "edit", condition="status==draft")
        checker = PermissionChecker()

        assert checker.can(u, "edit", "doc",
                           resource_attrs={"status": "draft"}) is True
        assert checker.can(u, "edit", "doc",
                           resource_attrs={"status": "published"}) is False

    def test_condition_neq(self, sync_db):
        r, u = _setup(sync_db)
        grant(r, "doc", "edit", condition="status!=archived")
        checker = PermissionChecker()

        assert checker.can(u, "edit", "doc",
                           resource_attrs={"status": "published"}) is True
        assert checker.can(u, "edit", "doc",
                           resource_attrs={"status": "archived"}) is False

    def test_condition_supports_user_reference(self, sync_db):
        r, u = _setup(sync_db)
        grant(r, "doc", "edit", condition="owner_id==user.id")
        checker = PermissionChecker()

        attrs = {"owner_id": str(u.id)}
        assert checker.can(u, "edit", "doc", resource_attrs=attrs) is True
        assert checker.can(u, "edit", "doc",
                           resource_attrs={"owner_id": "999"}) is False

    def test_condition_fail_closed_on_unknown_operator(self, sync_db):
        r, u = _setup(sync_db)
        grant(r, "doc", "edit", condition="status > draft")
        assert PermissionChecker().can(
            u, "edit", "doc", resource_attrs={"status": "draft"}) is False

    def test_deny_wins_within_condition_tier(self, sync_db):
        r, u = _setup(sync_db)
        grant(r, "doc", "edit", effect="allow", condition="dept==sales",
              name="allow_sales")
        grant(r, "doc", "edit", effect="deny", condition="dept==sales",
              name="deny_sales")
        assert PermissionChecker().can(
            u, "edit", "doc", resource_attrs={"dept": "sales"}) is False

    def test_audit_hook_receives_decisions(self, sync_db):
        r, u = _setup(sync_db)
        grant(r, "user", "delete")
        events = []
        checker = PermissionChecker(on_decision=events.append)

        checker.can(u, "delete", "user")
        checker.can(u, "update", "user")

        assert len(events) == 2
        assert events[0]["allowed"] is True
        assert events[0]["action"] == "delete"
        assert events[0]["user_id"] == u.id
        assert "tenant_id" not in events[0]
        assert events[1]["allowed"] is False

    def test_audit_persists_via_permission_audit_model(self, sync_db):
        r, u = _setup(sync_db)
        grant(r, "user", "delete")

        def write_audit(e):
            PermissionAudit(
                user_id=e["user_id"], action=e["action"],
                resource=e["resource"], instance_id=e["instance_id"],
                allowed=e["allowed"], reason=e["reason"],
            ).save()

        checker = PermissionChecker(on_decision=write_audit)
        checker.can(u, "delete", "user")

        rows = PermissionAudit.query().all()
        assert len(rows) == 1
        assert rows[0].allowed is True
        assert rows[0].resource == "user"

        assert eval_condition("a==b", {"a": "b"}, None) is True
        assert eval_condition("a!=b", {"a": "b"}, None) is False
