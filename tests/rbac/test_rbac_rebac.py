# tests/rhosocial/activerecord_test/rbac/test_rbac_rebac.py
"""ReBAC relation-tuple tests + policy export/import."""

import json

from rhosocial.user.rbac.rebac import RelationTuple
from rhosocial.user.rbac.checker import PermissionChecker
from rhosocial.user.rbac.policy import export_policy, import_policy

from helpers import make_user, make_role, grant, assign


class TestRelationTuple:

    def test_grant_and_check(self, sync_db):
        checker = PermissionChecker()
        checker.grant_relation("doc", "42", "viewer", "user", "7")
        assert checker.can_via_relation("user", "7", "viewer", "doc", "42")

    def test_no_tuple_denies(self, sync_db):
        assert not PermissionChecker().can_via_relation(
            "user", "99", "editor", "doc", "1")

    def test_revoke(self, sync_db):
        checker = PermissionChecker()
        checker.grant_relation("doc", "42", "viewer", "user", "7")
        assert checker.revoke_relation(
            "doc", "42", "viewer", "user", "7") == 1
        assert not checker.can_via_relation(
            "user", "7", "viewer", "doc", "42")

    def test_grant_idempotent(self, sync_db):
        checker = PermissionChecker()
        checker.grant_relation("doc", "42", "viewer", "user", "7")
        checker.grant_relation("doc", "42", "viewer", "user", "7")
        assert len(RelationTuple.query().where(
            RelationTuple.c.object_id == "42").all()) == 1


class TestPolicyExportImport:

    def _seed(self, backend):
        u = make_user("alice")
        r = make_role("admin")
        grant(r, "doc", "read", name="read_doc")
        assign(u, r)
        checker = PermissionChecker()
        checker.grant_relation("doc", "42", "viewer", "user", str(u.id))
        return u

    def test_export_structure(self, sync_db):
        self._seed(sync_db)
        policy = export_policy(sync_db)

        assert policy["roles"][0]["name"] == "admin"
        assert any(p["action"] == "read" and p["resource"] == "doc"
                   for p in policy["permissions"])
        assert any(ur["user"] == "alice" and ur["role"] == "admin"
                   for ur in policy["user_roles"])
        assert any("#viewer@" in rt for rt in policy["relation_tuples"])

    def test_export_json_serialisable(self, sync_db):
        self._seed(sync_db)
        policy = export_policy(sync_db)
        assert json.loads(json.dumps(policy)) == policy

    def test_import_round_trip(self, sync_db):
        self._seed(sync_db)
        policy = export_policy(sync_db)

        from rhosocial.user.app.local.migrations import run_migrations
        from rhosocial.activerecord.backend.migration import MigrationDirection

        run_migrations(sync_db, MigrationDirection.DOWN)
        run_migrations(sync_db)

        counts = import_policy(sync_db, policy, create_missing_users=True)
        assert counts["roles"] == 1
        assert counts["permissions"] == 1
        assert counts["users"] == 1
        assert counts["relation_tuples"] == 1

        from rhosocial.user.app.local.profile import find_by_username
        imported = find_by_username("alice")
        assert imported is not None
        assert PermissionChecker().can(imported, "read", "doc") is True
