# apps/user_app/src/rhosocial/user_app/inputs.py
"""Typed inputs for the default user application's actions.

Every action input subclasses ``PydanticInput`` (the ``[pydantic]`` extra of
rhosocial-agentplane), so validation is declared here -- fields and
constraints -- and never in an Action or a shell.
"""

from typing import Optional

from pydantic import Field
from rhosocial.agentplane.extras.pydantic import PydanticInput


class UsersListInput(PydanticInput):
    """Filters for ``users.list``."""

    status: Optional[str] = Field(
        default=None,
        max_length=16,
        description="Only users whose profile status matches (active / disabled).",
    )
    limit: int = Field(default=50, ge=1, le=500, description="Page size.")
    offset: int = Field(default=0, ge=0, description="Rows to skip.")


class UserGetInput(PydanticInput):
    """Address one user."""

    user_id: int = Field(ge=1, description="users.id")


class UserEnableInput(PydanticInput):
    """Re-activate one user."""

    user_id: int = Field(ge=1, description="users.id")


class UserDisableInput(PydanticInput):
    """Disable one user."""

    user_id: int = Field(ge=1, description="users.id")


class GroupsListInput(PydanticInput):
    """Paging for ``groups.list``."""

    limit: int = Field(default=50, ge=1, le=500, description="Page size.")
    offset: int = Field(default=0, ge=0, description="Rows to skip.")


class GroupCreateInput(PydanticInput):
    """Create a group, optionally under a parent (RBAC1 inheritance)."""

    name: str = Field(min_length=1, max_length=128, description="Unique group name.")
    parent_id: Optional[int] = Field(
        default=None,
        ge=1,
        description="Parent group id; omitted for a root group.",
    )


class RoleAssignInput(PydanticInput):
    """Assign a role to a user."""

    user_id: int = Field(ge=1, description="users.id")
    role_id: int = Field(ge=1, description="roles.id")


class RoleRevokeInput(PydanticInput):
    """Revoke a role from a user."""

    user_id: int = Field(ge=1, description="users.id")
    role_id: int = Field(ge=1, description="roles.id")


class PermissionsListInput(PydanticInput):
    """Paging for ``permissions.list``."""

    limit: int = Field(default=50, ge=1, le=500, description="Page size.")
    offset: int = Field(default=0, ge=0, description="Rows to skip.")


class AuditsListInput(PydanticInput):
    """Filters for ``audits.list``."""

    user_id: Optional[int] = Field(
        default=None,
        ge=1,
        description="Only decisions recorded for this user.",
    )
    limit: int = Field(default=50, ge=1, le=500, description="Page size.")
    offset: int = Field(default=0, ge=0, description="Rows to skip.")


__all__ = [
    "UsersListInput",
    "UserGetInput",
    "UserEnableInput",
    "UserDisableInput",
    "GroupsListInput",
    "GroupCreateInput",
    "RoleAssignInput",
    "RoleRevokeInput",
    "PermissionsListInput",
    "AuditsListInput",
]
