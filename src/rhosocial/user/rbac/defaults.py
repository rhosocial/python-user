# src/rhosocial/user/rbac/defaults.py
"""The default identity-domain RBAC policy, and its idempotent seeding.

This is a *starting point*, not a closed vocabulary. It declares the roles and
permissions the user system itself needs; an application is free to replace it,
extend it, or seed its own domain roles (for example a tracker's ``ghat_admin``)
with :func:`rhosocial.user.rbac.policy.import_policy`.

What gets seeded
----------------

Only definitions: roles, permissions and the links between them. No users and
no groups -- assigning a role to a person is a deliberate deployment step
(``rar-user role assign`` / group membership), and an empty directory is the
honest starting state.

Permission names follow the application scope vocabulary
(``<resource>:<action>``), so a token scope and an RBAC check spell the same
thing: ``user.users:read`` is both.

Role model
----------

``super_admin``
    One ``*:*`` permission. The checker treats ``"*"`` in either column as a
    wildcard, so a new permission is covered without editing this role.
``identity_admin``
    The identity domain's administrator ("scenario admin" template): every
    user-system permission.
``group_admin``
    The capability to administer *a* group. The capability is not the scope:
    a decision site must also find the relation tuple
    ``group:<id>#admin@user:<id>`` (``can_via_relation``) before letting the
    caller act on group ``<id>``. A role grants what, the tuple grants where.
``auditor``
    Read-only across the domain, including the audit log.
``user``
    Self-service only: read and update one's own profile.

Beyond the identity domain, a "scenario admin" is a group carrying the
scenario's role (e.g. group ``ghat-admins`` + role ``ghat_admin``); members
inherit it through ``rbac.groups``. That pattern needs no new mechanism and is
therefore not seeded here.
"""

from typing import Any, Dict, Mapping, Optional, Tuple

#: Every permission the user system ships with. ``resource``/``action`` are what
#: the checker compares; ``name`` is the scope string shown to operators.
DEFAULT_PERMISSIONS: Tuple[Dict[str, str], ...] = (
    {"name": "*:*", "resource": "*", "action": "*"},
    {"name": "user.users:read", "resource": "user.users", "action": "read"},
    {"name": "user.users:write", "resource": "user.users", "action": "write"},
    {"name": "user.groups:read", "resource": "user.groups", "action": "read"},
    {"name": "user.groups:write", "resource": "user.groups", "action": "write"},
    {"name": "user.groups:admin", "resource": "user.groups", "action": "admin"},
    {"name": "user.roles:read", "resource": "user.roles", "action": "read"},
    {"name": "user.roles:write", "resource": "user.roles", "action": "write"},
    {
        "name": "user.permissions:read",
        "resource": "user.permissions",
        "action": "read",
    },
    {"name": "user.audits:read", "resource": "user.audits", "action": "read"},
    {"name": "user.self:read", "resource": "user.self", "action": "read"},
    {"name": "user.self:write", "resource": "user.self", "action": "write"},
)

#: The preset roles. Adding an application role is a separate import; these are
#: the identities the user system needs to manage itself.
DEFAULT_ROLES: Tuple[Dict[str, str], ...] = (
    {
        "name": "super_admin",
        "description": "Global administrator; holds the wildcard permission.",
    },
    {
        "name": "identity_admin",
        "description": "Administers the identity domain (users, groups, roles).",
    },
    {
        "name": "group_admin",
        "description": "Administers one group; scope comes from a relation tuple.",
    },
    {
        "name": "auditor",
        "description": "Read-only access, including the permission audit log.",
    },
    {
        "name": "user",
        "description": "Regular user; self-service on their own profile.",
    },
)

#: Which permissions each preset role carries.
DEFAULT_ROLE_PERMISSIONS: Mapping[str, Tuple[str, ...]] = {
    "super_admin": ("*:*",),
    "identity_admin": (
        "user.users:read",
        "user.users:write",
        "user.groups:read",
        "user.groups:write",
        "user.groups:admin",
        "user.roles:read",
        "user.roles:write",
        "user.permissions:read",
        "user.audits:read",
        "user.self:read",
        "user.self:write",
    ),
    "group_admin": (
        "user.users:read",
        "user.groups:read",
        "user.groups:admin",
    ),
    "auditor": (
        "user.users:read",
        "user.groups:read",
        "user.roles:read",
        "user.permissions:read",
        "user.audits:read",
    ),
    "user": (
        "user.self:read",
        "user.self:write",
    ),
}


def default_policy() -> Dict[str, Any]:
    """Return the default policy in :func:`import_policy`'s JSON shape.

    A fresh dict every call, so a caller can edit it before seeding.
    """
    return {
        "roles": [dict(role) for role in DEFAULT_ROLES],
        "permissions": [dict(permission) for permission in DEFAULT_PERMISSIONS],
        "role_permissions": [
            {"role": role, "permission": permission}
            for role, permissions in DEFAULT_ROLE_PERMISSIONS.items()
            for permission in permissions
        ],
    }


def seed_default_rbac(
    backend, *, policy: Optional[Dict[str, Any]] = None
) -> Dict[str, int]:
    """Seed the default roles/permissions; safe to run on every deployment.

    Idempotent by name: existing roles and permissions are left as they are and
    missing links are added. Nothing is deleted, and no users or groups are
    created. Returns :func:`import_policy`'s per-kind creation counts.
    """
    from .policy import import_policy

    return import_policy(backend, default_policy() if policy is None else policy)


__all__ = [
    "DEFAULT_PERMISSIONS",
    "DEFAULT_ROLES",
    "DEFAULT_ROLE_PERMISSIONS",
    "default_policy",
    "seed_default_rbac",
]
