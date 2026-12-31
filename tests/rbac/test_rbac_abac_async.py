# tests/rhosocial/activerecord_test/rbac/test_rbac_abac_async.py
"""Async ABAC-condition + decision-audit tests (mirror of test_rbac_abac.py)."""

import pytest

from rhosocial.user.rbac.checker import AsyncPermissionChecker
from rhosocial.user.models.rbac.audits import AsyncPermissionAudit
from rhosocial.user.models.rbac.models import AsyncUserRole

from helpers import make_user_async, make_role_async, grant_async


async def _setup(async_db):
    u = await make_user_async("alice")
    r = await make_role_async("editor")
    await AsyncUserRole(user_id=u.id, role_id=r.id).save()
    return r, u


class TestAsyncABAC:

    @pytest.mark.asyncio
    async def test_condition_eq_allows_matching_attrs(self, async_db):
        r, u = await _setup(async_db)
        await grant_async(r, "doc", "edit", condition="status==draft")
        checker = AsyncPermissionChecker()

        assert await checker.can(u, "edit", "doc",
                                 resource_attrs={"status": "draft"}) is True
        assert await checker.can(u, "edit", "doc",
                                 resource_attrs={"status": "published"}) is False

    @pytest.mark.asyncio
    async def test_condition_supports_user_reference(self, async_db):
        r, u = await _setup(async_db)
        await grant_async(r, "doc", "edit", condition="owner_id==user.id")
        checker = AsyncPermissionChecker()

        assert await checker.can(u, "edit", "doc",
                                 resource_attrs={"owner_id": str(u.id)}) is True
        assert await checker.can(u, "edit", "doc",
                                 resource_attrs={"owner_id": "999"}) is False

    @pytest.mark.asyncio
    async def test_condition_fail_closed_on_unknown_operator(self, async_db):
        r, u = await _setup(async_db)
        await grant_async(r, "doc", "edit", condition="status > draft")
        assert await AsyncPermissionChecker().can(
            u, "edit", "doc", resource_attrs={"status": "draft"}) is False

    @pytest.mark.asyncio
    async def test_audit_hook_receives_decisions(self, async_db):
        r, u = await _setup(async_db)
        await grant_async(r, "user", "delete")
        events = []
        checker = AsyncPermissionChecker(on_decision=events.append)

        await checker.can(u, "delete", "user")
        await checker.can(u, "update", "user")

        assert len(events) == 2
        assert events[0]["allowed"] is True
        assert events[1]["allowed"] is False

    @pytest.mark.asyncio
    async def test_audit_persists_via_permission_audit_model(self, async_db):
        r, u = await _setup(async_db)
        await grant_async(r, "user", "delete")

        checker = AsyncPermissionChecker()
        await checker.can(u, "delete", "user")

        row = AsyncPermissionAudit(
            user_id=u.id, action="delete", resource="user",
            allowed=True, reason="granted",
        )
        await row.save()

        rows = await AsyncPermissionAudit.query().all()
        assert len(rows) == 1
        assert rows[0].allowed is True
