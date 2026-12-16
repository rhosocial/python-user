# src/rhosocial/user/rbac/models.py
"""RBAC core models — roles, permissions and their assignments.

- ``Role`` / ``Permission`` are global entities with unique names;
- ``UserRole`` / ``RolePermission`` are composite-PK join tables, so the
  database itself prevents duplicate assignments;
- ``Permission`` carries an optional ``instance_id`` (object-level / RBAC2)
  and an ``effect`` ("allow" | "deny") for deny-precedence, plus an optional
  ABAC ``condition``.

Optional modules extend this core and register on import:

    from rhosocial.user.rbac import groups   # group inheritance (RBAC1)
    from rhosocial.user.rbac import rebac    # relation tuples (Zanzibar)
    from rhosocial.user.rbac import audits   # permission decision log
"""

from typing import ClassVar, Literal, Optional

try:
    from typing import Annotated
except ImportError:  # Python 3.8
    from typing_extensions import Annotated

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base import (
    UseConstraint,
    UseSqlType,
)
from rhosocial.activerecord.relation import (
    HasMany, BelongsTo,
    AsyncHasMany, AsyncBelongsTo,
)
from rhosocial.activerecord.relation.cache import CacheConfig
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.field import (
    IntegerPKMixin, DefaultTimestampMixin, CompositePKMixin,
)
from rhosocial.activerecord.backend.expression import (
    ColumnDefaultConstraint,
    ColumnUniqueConstraint,
)
from rhosocial.activerecord.backend.expression.types import (
    IntegerType, TextType, VarCharType,
)

from .._sources import register_source

_RELATION_CACHE = CacheConfig(enabled=True, ttl=300, max_size=100)

#: The name of the role that must always remain reachable.
SUPER_ADMIN_ROLE = "super_admin"


# =========================================================================
# Role / Permission
# =========================================================================

@register_source("rbac")
class Role(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """RBAC role (unique name)."""
    @classmethod
    def table_name(cls):
        return "roles"

    name: Annotated[
        str,
        UseSqlType(VarCharType(length=128)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    description: Annotated[Optional[str], UseSqlType(TextType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()

    # M:N to Permission via the RolePermission join table.
    role_permissions: ClassVar[HasMany["RolePermission"]] = HasMany(
        foreign_key="role_id",
        cache_config=_RELATION_CACHE,
    )

    def delete(self) -> int:
        """Delete an ordinary role; ``super_admin`` can only go through recovery.

        Generic row deletion cannot tell a mistyped target from the last way
        back into the system, so the library refuses the name itself.
        """
        if self.name == SUPER_ADMIN_ROLE:
            raise ValueError(
                "the super_admin role is protected; use the recovery workflow"
            )
        return super().delete()


class AsyncRole(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async RBAC role."""
    @classmethod
    def table_name(cls):
        return "roles"

    name: Annotated[
        str,
        UseSqlType(VarCharType(length=128)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    description: Annotated[Optional[str], UseSqlType(TextType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()

    role_permissions: ClassVar[AsyncHasMany["AsyncRolePermission"]] = AsyncHasMany(
        foreign_key="role_id",
        cache_config=_RELATION_CACHE,
    )

    async def delete(self) -> int:
        """Asynchronous counterpart of :meth:`Role.delete`."""
        if self.name == SUPER_ADMIN_ROLE:
            raise ValueError(
                "the super_admin role is protected; use the recovery workflow"
            )
        return await super().delete()


@register_source("rbac")
class Permission(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """RBAC permission (resource + action, optional instance / effect / ABAC).

    ``instance_id`` enables object-level permissions (RBAC2): when set, the
    permission applies to a specific resource instance; when None it is a
    wildcard over (resource, action). ``effect`` enables deny-precedence.
    ``condition`` is an optional ABAC clause ("attr==value" / "attr!=value").
    """
    @classmethod
    def table_name(cls):
        return "permissions"

    name: Annotated[
        str,
        UseSqlType(VarCharType(length=128)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    resource: Annotated[str, UseSqlType(VarCharType(length=128))]
    action: Annotated[str, UseSqlType(VarCharType(length=64))]
    effect: Annotated[
        Literal["allow", "deny"],
        UseSqlType(VarCharType(length=16)),
        UseConstraint(ColumnDefaultConstraint, value="allow"),
    ] = "allow"
    instance_id: Annotated[Optional[str], UseSqlType(TextType())] = None
    condition: Annotated[Optional[str], UseSqlType(TextType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()

    role_permissions: ClassVar[HasMany["RolePermission"]] = HasMany(
        foreign_key="permission_id",
        cache_config=_RELATION_CACHE,
    )


class AsyncPermission(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async RBAC permission."""
    @classmethod
    def table_name(cls):
        return "permissions"

    name: Annotated[
        str,
        UseSqlType(VarCharType(length=128)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    resource: Annotated[str, UseSqlType(VarCharType(length=128))]
    action: Annotated[str, UseSqlType(VarCharType(length=64))]
    effect: Annotated[
        Literal["allow", "deny"],
        UseSqlType(VarCharType(length=16)),
        UseConstraint(ColumnDefaultConstraint, value="allow"),
    ] = "allow"
    instance_id: Annotated[Optional[str], UseSqlType(TextType())] = None
    condition: Annotated[Optional[str], UseSqlType(TextType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()

    role_permissions: ClassVar[AsyncHasMany["AsyncRolePermission"]] = AsyncHasMany(
        foreign_key="permission_id",
        cache_config=_RELATION_CACHE,
    )


# =========================================================================
# Join tables — composite PK prevents duplicate assignments
# =========================================================================

@register_source("rbac")
class UserRole(CompositePKMixin, DefaultTimestampMixin, ActiveRecord):
    """User <-> Role association (composite PK user_id+role_id)."""
    @classmethod
    def table_name(cls):
        return "user_roles"

    @classmethod
    def primary_key(cls):
        return ("user_id", "role_id")

    user_id: Annotated[int, UseSqlType(IntegerType())]
    role_id: Annotated[int, UseSqlType(IntegerType())]

    #: Joins are deleted with the row they point at: a grant that names a
    #: role or user that no longer exists is not a fact about anything.
    __foreign_keys__ = {
        "user_id": ("users", "id", "cascade"),
        "role_id": ("roles", "id", "cascade"),
    }

    c: ClassVar[FieldProxy] = FieldProxy()

    role: ClassVar[BelongsTo["Role"]] = BelongsTo(
        foreign_key="role_id",
        cache_config=_RELATION_CACHE,
    )


class AsyncUserRole(CompositePKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async User <-> Role association."""
    @classmethod
    def table_name(cls):
        return "user_roles"

    @classmethod
    def primary_key(cls):
        return ("user_id", "role_id")

    user_id: Annotated[int, UseSqlType(IntegerType())]
    role_id: Annotated[int, UseSqlType(IntegerType())]

    c: ClassVar[FieldProxy] = FieldProxy()

    role: ClassVar[AsyncBelongsTo["AsyncRole"]] = AsyncBelongsTo(
        foreign_key="role_id",
        cache_config=_RELATION_CACHE,
    )


@register_source("rbac")
class RolePermission(CompositePKMixin, DefaultTimestampMixin, ActiveRecord):
    """Role <-> Permission association (composite PK role_id+permission_id)."""
    @classmethod
    def table_name(cls):
        return "role_permissions"

    @classmethod
    def primary_key(cls):
        return ("role_id", "permission_id")

    role_id: Annotated[int, UseSqlType(IntegerType())]
    permission_id: Annotated[int, UseSqlType(IntegerType())]

    #: Joins are deleted with the row they point at: a grant that names a
    #: role or user that no longer exists is not a fact about anything.
    __foreign_keys__ = {
        "role_id": ("roles", "id", "cascade"),
        "permission_id": ("permissions", "id", "cascade"),
    }

    c: ClassVar[FieldProxy] = FieldProxy()

    permission: ClassVar[BelongsTo["Permission"]] = BelongsTo(
        foreign_key="permission_id",
        cache_config=_RELATION_CACHE,
    )


class AsyncRolePermission(CompositePKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async Role <-> Permission association."""
    @classmethod
    def table_name(cls):
        return "role_permissions"

    @classmethod
    def primary_key(cls):
        return ("role_id", "permission_id")

    role_id: Annotated[int, UseSqlType(IntegerType())]
    permission_id: Annotated[int, UseSqlType(IntegerType())]

    c: ClassVar[FieldProxy] = FieldProxy()

    permission: ClassVar[AsyncBelongsTo["AsyncPermission"]] = AsyncBelongsTo(
        foreign_key="permission_id",
        cache_config=_RELATION_CACHE,
    )
