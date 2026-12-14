# tests/user_app/test_actions.py
"""Action-level tests: dispatch through the application's async surface."""

from typing import Any, Optional

import pytest

from rhosocial.agentplane.context import ActionContext
from rhosocial.agentplane.errors import Unauthenticated

from rhosocial.user_app.inputs import (
    AuditsListInput,
    GroupCreateInput,
    GroupsListInput,
    PermissionsListInput,
    RoleAssignInput,
    RoleRevokeInput,
    UserDisableInput,
    UserEnableInput,
    UserGetInput,
    UsersListInput,
)


async def _dispatch(
    application,
    action_id: str,
    payload: Any,
    *,
    token: Optional[str] = None,
) -> Any:
    ctx = ActionContext(credential=token, input=payload)
    return await application.dispatch(action_id, ctx)


async def test_list_users(application, seeded, operator_token):
    result = await _dispatch(application, "users.list", UsersListInput(), token=operator_token)
    assert [row["username"] for row in result["data"]] == ["alice"]


async def test_get_user(application, seeded, operator_token):
    result = await _dispatch(
        application,
        "users.get",
        UserGetInput(user_id=seeded["user_id"]),
        token=operator_token,
    )
    assert result["data"]["id"] == seeded["user_id"]
    assert result["data"]["display_name"] == "Alice"


async def test_disable_then_enable_user(application, seeded, operator_token):
    disabled = await _dispatch(
        application,
        "users.disable",
        UserDisableInput(user_id=seeded["user_id"]),
        token=operator_token,
    )
    assert disabled["data"]["status"] == "disabled"

    enabled = await _dispatch(
        application,
        "users.enable",
        UserEnableInput(user_id=seeded["user_id"]),
        token=operator_token,
    )
    assert enabled["data"]["status"] == "active"


async def test_create_group(application, seeded, operator_token):
    result = await _dispatch(
        application,
        "groups.create",
        GroupCreateInput(name="platform"),
        token=operator_token,
    )
    assert result["data"]["name"] == "platform"

    listed = await _dispatch(application, "groups.list", GroupsListInput(), token=operator_token)
    assert [row["name"] for row in listed["data"]] == ["engineering", "platform"]


async def test_assign_and_revoke_role(application, seeded, operator_token):
    assigned = await _dispatch(
        application,
        "roles.assign",
        RoleAssignInput(user_id=seeded["user_id"], role_id=seeded["role_id"]),
        token=operator_token,
    )
    assert assigned["data"]["created"] == 1

    revoked = await _dispatch(
        application,
        "roles.revoke",
        RoleRevokeInput(user_id=seeded["user_id"], role_id=seeded["role_id"]),
        token=operator_token,
    )
    assert revoked["data"]["removed"] == 1


async def test_list_permissions_and_audits(application, seeded, operator_token):
    permissions = await _dispatch(
        application, "permissions.list", PermissionsListInput(), token=operator_token
    )
    assert [row["name"] for row in permissions["data"]] == ["read_doc"]

    audits = await _dispatch(application, "audits.list", AuditsListInput(), token=operator_token)
    assert [row["reason"] for row in audits["data"]] == ["seed"]


async def test_dispatch_without_bearer_is_unauthenticated(application, seeded):
    with pytest.raises(Unauthenticated):
        await _dispatch(application, "users.list", UsersListInput())
