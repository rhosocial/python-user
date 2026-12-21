# src/rhosocial/user/app/agentplane/app.py
"""Application factory for the default user application.

One Controller's worth of ActionSpecs is declared here once; every shell
(FastAPI REST, async CLI, and later MCP / web) is generated from the same
list.  The operator bearer is a static in-memory principal for v0 -- the
"ghat-style" single key -- and it carries every scope the app knows.
"""

from rhosocial.agentplane import (
    AccessConfig,
    ActionSpec,
    CliBinding,
    LoggingConfig,
    Principal,
    RestBinding,
)
from rhosocial.agentplane.application.async_ import AsyncApplication, AsyncMountedAction
from rhosocial.agentplane.core.container.async_ import AsyncContainer
from rhosocial.agentplane.security.async_ import AsyncInMemoryUserDirectory
from rhosocial.agentplane.surfaces.async_ import arest_surface

from .actions import (
    AssignRole,
    CreateGroup,
    DisableUser,
    EnableUser,
    GetUser,
    ListAudits,
    ListGroups,
    ListPermissions,
    ListUsers,
    RevokeRole,
)
from .inputs import (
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
from .settings import Settings

#: Scope vocabulary: ``user.<resource>:<action>``.
SCOPE_USERS_READ = "user.users:read"
SCOPE_USERS_WRITE = "user.users:write"
SCOPE_GROUPS_READ = "user.groups:read"
SCOPE_GROUPS_WRITE = "user.groups:write"
SCOPE_ROLES_WRITE = "user.roles:write"
SCOPE_PERMISSIONS_READ = "user.permissions:read"
SCOPE_AUDITS_READ = "user.audits:read"

#: Every scope this application can check; the operator key holds them all.
ALL_SCOPES = frozenset(
    {
        SCOPE_USERS_READ,
        SCOPE_USERS_WRITE,
        SCOPE_GROUPS_READ,
        SCOPE_GROUPS_WRITE,
        SCOPE_ROLES_WRITE,
        SCOPE_PERMISSIONS_READ,
        SCOPE_AUDITS_READ,
    }
)

API_PREFIX = "/api/v1"
SURFACE_NAME = "api"
OPERATOR_SUBJECT = "operator"


def controller_specs() -> tuple[ActionSpec, ...]:
    """The single declaration list every shell is generated from."""
    return (
        ActionSpec(
            id="users.list",
            action=ListUsers(),
            track="async",
            summary="List users",
            input=UsersListInput,
            scopes=frozenset({SCOPE_USERS_READ}),
            effect="read",
            rest=RestBinding(path=f"{API_PREFIX}/users", method="GET", tags=("users",)),
            cli=CliBinding(command=("user", "list"), help="List users"),
        ),
        ActionSpec(
            id="users.get",
            action=GetUser(),
            track="async",
            summary="Show one user",
            input=UserGetInput,
            scopes=frozenset({SCOPE_USERS_READ}),
            effect="read",
            rest=RestBinding(
                path=f"{API_PREFIX}/users/{{user_id}}",
                method="GET",
                tags=("users",),
            ),
            cli=CliBinding(command=("user", "show"), help="Show one user"),
        ),
        ActionSpec(
            id="users.enable",
            action=EnableUser(),
            track="async",
            summary="Enable a user",
            input=UserEnableInput,
            scopes=frozenset({SCOPE_USERS_WRITE}),
            effect="write",
            idempotent=True,
            rest=RestBinding(
                path=f"{API_PREFIX}/users/{{user_id}}/enable",
                method="POST",
                tags=("users",),
            ),
            cli=CliBinding(
                command=("user", "enable"), help="Set a user's status to active"
            ),
        ),
        ActionSpec(
            id="users.disable",
            action=DisableUser(),
            track="async",
            summary="Disable a user",
            input=UserDisableInput,
            scopes=frozenset({SCOPE_USERS_WRITE}),
            effect="write",
            idempotent=True,
            rest=RestBinding(
                path=f"{API_PREFIX}/users/{{user_id}}/disable",
                method="POST",
                tags=("users",),
            ),
            cli=CliBinding(
                command=("user", "disable"), help="Set a user's status to disabled"
            ),
        ),
        ActionSpec(
            id="groups.list",
            action=ListGroups(),
            track="async",
            summary="List groups",
            input=GroupsListInput,
            scopes=frozenset({SCOPE_GROUPS_READ}),
            effect="read",
            rest=RestBinding(
                path=f"{API_PREFIX}/groups", method="GET", tags=("groups",)
            ),
            cli=CliBinding(command=("group", "list"), help="List groups"),
        ),
        ActionSpec(
            id="groups.create",
            action=CreateGroup(),
            track="async",
            summary="Create a group",
            input=GroupCreateInput,
            scopes=frozenset({SCOPE_GROUPS_WRITE}),
            effect="write",
            idempotent=False,
            rest=RestBinding(
                path=f"{API_PREFIX}/groups", method="POST", tags=("groups",)
            ),
            cli=CliBinding(command=("group", "create"), help="Create a group"),
        ),
        ActionSpec(
            id="roles.assign",
            action=AssignRole(),
            track="async",
            summary="Assign a role to a user",
            input=RoleAssignInput,
            scopes=frozenset({SCOPE_ROLES_WRITE}),
            effect="write",
            idempotent=True,
            rest=RestBinding(
                path=f"{API_PREFIX}/roles/assign", method="POST", tags=("roles",)
            ),
            cli=CliBinding(command=("role", "assign"), help="Assign a role to a user"),
        ),
        ActionSpec(
            id="roles.revoke",
            action=RevokeRole(),
            track="async",
            summary="Revoke a role from a user",
            input=RoleRevokeInput,
            scopes=frozenset({SCOPE_ROLES_WRITE}),
            effect="write",
            idempotent=True,
            rest=RestBinding(
                path=f"{API_PREFIX}/roles/revoke", method="POST", tags=("roles",)
            ),
            cli=CliBinding(
                command=("role", "revoke"), help="Revoke a role from a user"
            ),
        ),
        ActionSpec(
            id="permissions.list",
            action=ListPermissions(),
            track="async",
            summary="List permissions",
            input=PermissionsListInput,
            scopes=frozenset({SCOPE_PERMISSIONS_READ}),
            effect="read",
            rest=RestBinding(
                path=f"{API_PREFIX}/permissions",
                method="GET",
                tags=("permissions",),
            ),
            cli=CliBinding(command=("permission", "list"), help="List permissions"),
        ),
        ActionSpec(
            id="audits.list",
            action=ListAudits(),
            track="async",
            summary="List permission audits",
            input=AuditsListInput,
            scopes=frozenset({SCOPE_AUDITS_READ}),
            effect="read",
            rest=RestBinding(
                path=f"{API_PREFIX}/audits", method="GET", tags=("audits",)
            ),
            cli=CliBinding(command=("audit", "list"), help="List permission audits"),
        ),
    )


def build_application(settings: Settings) -> AsyncApplication:
    """Assemble the async application shared by every shell."""
    if not settings.bearer_token:
        raise ValueError("Settings.bearer_token is required")
    operator = Principal(subject=OPERATOR_SUBJECT, scopes=ALL_SCOPES)
    directory = AsyncInMemoryUserDirectory({settings.bearer_token: operator})
    surface = arest_surface(
        access=AccessConfig(credential="bearer", resolver=directory),
        logging=LoggingConfig(),
        name=SURFACE_NAME,
    )
    return AsyncApplication(
        title="rhosocial-user",
        settings=settings,
        container=AsyncContainer(settings=settings),
        actions=tuple(
            AsyncMountedAction(spec=spec, surface=SURFACE_NAME)
            for spec in controller_specs()
        ),
        surfaces={SURFACE_NAME: surface},
    )


__all__ = [
    "ALL_SCOPES",
    "API_PREFIX",
    "SURFACE_NAME",
    "controller_specs",
    "build_application",
]
