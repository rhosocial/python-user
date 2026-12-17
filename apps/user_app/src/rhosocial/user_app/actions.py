# apps/user_app/src/rhosocial/user_app/actions.py
"""Standalone async Actions for the default user application.

Each Action is one use case.  It calls the ``rhosocial.user`` management
APIs and never composes an ORM query itself; the only logic here is mapping
the library's Python-level failures onto agentplane's semantic errors.
"""

from typing import Any

from rhosocial.agentplane.action.async_ import AsyncAction
from rhosocial.agentplane.context import ActionContext
from rhosocial.agentplane.errors import (
    NotFound,
    ServiceUnavailable,
    ValidationError,
)
from .keycloak_admin import KeycloakAdminError
from .management import (
    assign_role_async,
    create_group_async,
    get_user_async,
    list_groups_async,
    list_permission_audits_async,
    list_permissions_async,
    list_users_async,
    revoke_role_async,
    set_user_status_async,
)


def _not_found(exc: LookupError) -> NotFound:
    return NotFound(str(exc) or "not found")


def _invalid(exc: ValueError) -> ValidationError:
    return ValidationError(str(exc) or "invalid request")


class ListUsers(AsyncAction):
    """List users with their optional profile rows."""

    async def run(self, ctx: ActionContext) -> Any:
        rows = await list_users_async(
            status=ctx.input.status,
            limit=ctx.input.limit,
            offset=ctx.input.offset,
        )
        return {"data": rows}


class GetUser(AsyncAction):
    """Show one user."""

    async def run(self, ctx: ActionContext) -> Any:
        user = await get_user_async(ctx.input.user_id)
        if user is None:
            raise NotFound(f"user {ctx.input.user_id} not found")
        return {"data": user}


class EnableUser(AsyncAction):
    """Set a user's profile status back to active."""

    async def run(self, ctx: ActionContext) -> Any:
        try:
            user = await set_user_status_async(ctx.input.user_id, "active")
        except LookupError as exc:
            raise _not_found(exc) from exc
        except ValueError as exc:
            raise _invalid(exc) from exc
        except KeycloakAdminError as exc:
            raise ServiceUnavailable(str(exc)) from exc
        return {"data": user}


class DisableUser(AsyncAction):
    """Mark a user as disabled."""

    async def run(self, ctx: ActionContext) -> Any:
        try:
            user = await set_user_status_async(ctx.input.user_id, "disabled")
        except LookupError as exc:
            raise _not_found(exc) from exc
        except ValueError as exc:
            raise _invalid(exc) from exc
        except KeycloakAdminError as exc:
            raise ServiceUnavailable(str(exc)) from exc
        return {"data": user}


class ListGroups(AsyncAction):
    """List RBAC groups."""

    async def run(self, ctx: ActionContext) -> Any:
        rows = await list_groups_async(
            limit=ctx.input.limit,
            offset=ctx.input.offset,
        )
        return {"data": rows}


class CreateGroup(AsyncAction):
    """Create an RBAC group."""

    async def run(self, ctx: ActionContext) -> Any:
        try:
            group = await create_group_async(
                ctx.input.name,
                parent_id=ctx.input.parent_id,
            )
        except LookupError as exc:
            raise _not_found(exc) from exc
        except ValueError as exc:
            raise _invalid(exc) from exc
        return {"data": group}


class AssignRole(AsyncAction):
    """Assign a role to a user."""

    async def run(self, ctx: ActionContext) -> Any:
        try:
            result = await assign_role_async(ctx.input.user_id, ctx.input.role_id)
        except LookupError as exc:
            raise _not_found(exc) from exc
        return {"data": result}


class RevokeRole(AsyncAction):
    """Revoke a role from a user."""

    async def run(self, ctx: ActionContext) -> Any:
        result = await revoke_role_async(ctx.input.user_id, ctx.input.role_id)
        return {"data": result}


class ListPermissions(AsyncAction):
    """List RBAC permissions."""

    async def run(self, ctx: ActionContext) -> Any:
        rows = await list_permissions_async(
            limit=ctx.input.limit,
            offset=ctx.input.offset,
        )
        return {"data": rows}


class ListAudits(AsyncAction):
    """List recorded permission decisions (read-only)."""

    async def run(self, ctx: ActionContext) -> Any:
        rows = await list_permission_audits_async(
            user_id=ctx.input.user_id,
            limit=ctx.input.limit,
            offset=ctx.input.offset,
        )
        return {"data": rows}


__all__ = [
    "ListUsers",
    "GetUser",
    "EnableUser",
    "DisableUser",
    "ListGroups",
    "CreateGroup",
    "AssignRole",
    "RevokeRole",
    "ListPermissions",
    "ListAudits",
]
