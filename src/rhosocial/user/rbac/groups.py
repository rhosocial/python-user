# src/rhosocial/user/rbac/groups.py
"""Optional RBAC module: groups with inheritance (RBAC1).

Adopt-by-import:

    from rhosocial.user.rbac import groups

Registering this module adds ``groups`` / ``user_groups`` / ``group_roles``.
A group inherits the roles of all its ancestors (``parent_id`` chain), so a
user in a child group acquires the roles attached to its parent groups.
"""

from typing import ClassVar, Optional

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
from rhosocial.activerecord.backend.expression import (
    ColumnUniqueConstraint,
)
from rhosocial.activerecord.backend.expression.types import (
    IntegerType, VarCharType,
)
from rhosocial.activerecord.field import (
    IntegerPKMixin, DefaultTimestampMixin, CompositePKMixin,
)

from .._sources import register_source

_CACHE = CacheConfig(enabled=True, ttl=300, max_size=100)


@register_source("rbac")
class Group(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """Group with inheritance support via parent_id (self-reference)."""
    @classmethod
    def table_name(cls):
        return "groups"

    name: Annotated[
        str,
        UseSqlType(VarCharType(length=128)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    parent_id: Annotated[Optional[int], UseSqlType(IntegerType())] = None

    #: A child group keeps its parent from disappearing; the
    #: hierarchy must be re-parented or emptied first.
    __foreign_keys__ = {
        "parent_id": ("groups", "id", "restrict"),
    }

    c: ClassVar[FieldProxy] = FieldProxy()

    parent: ClassVar[BelongsTo["Group"]] = BelongsTo(
        foreign_key="parent_id", cache_config=_CACHE)
    children: ClassVar[HasMany["Group"]] = HasMany(
        foreign_key="parent_id", cache_config=_CACHE)
    group_roles: ClassVar[HasMany["GroupRole"]] = HasMany(
        foreign_key="group_id", cache_config=_CACHE)

    def delete(self) -> int:
        """Delete an emptied group; a parent with children is refused."""
        if Group.query().where(Group.c.parent_id == self.id).count():
            raise ValueError("group has children; delete or move them first")
        return super().delete()


class AsyncGroup(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async group with inheritance."""
    @classmethod
    def table_name(cls):
        return "groups"

    name: Annotated[
        str,
        UseSqlType(VarCharType(length=128)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    parent_id: Annotated[Optional[int], UseSqlType(IntegerType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()

    parent: ClassVar[AsyncBelongsTo["AsyncGroup"]] = AsyncBelongsTo(
        foreign_key="parent_id", cache_config=_CACHE)
    children: ClassVar[AsyncHasMany["AsyncGroup"]] = AsyncHasMany(
        foreign_key="parent_id", cache_config=_CACHE)
    group_roles: ClassVar[AsyncHasMany["AsyncGroupRole"]] = AsyncHasMany(
        foreign_key="group_id", cache_config=_CACHE)

    async def delete(self) -> int:
        """Asynchronous counterpart of :meth:`Group.delete`."""
        children = await (
            AsyncGroup.query().where(AsyncGroup.c.parent_id == self.id).count()
        )
        if children:
            raise ValueError("group has children; delete or move them first")
        return await super().delete()


@register_source("rbac")
class UserGroup(CompositePKMixin, DefaultTimestampMixin, ActiveRecord):
    """User <-> Group association (composite PK user_id+group_id)."""
    @classmethod
    def table_name(cls):
        return "user_groups"

    @classmethod
    def primary_key(cls):
        return ("user_id", "group_id")

    user_id: Annotated[int, UseSqlType(IntegerType())]
    group_id: Annotated[int, UseSqlType(IntegerType())]

    #: Joins are deleted with the row they point at: a grant that names a
    #: role or user that no longer exists is not a fact about anything.
    __foreign_keys__ = {
        "user_id": ("users", "id", "cascade"),
        "group_id": ("groups", "id", "cascade"),
    }

    c: ClassVar[FieldProxy] = FieldProxy()

    group: ClassVar[BelongsTo["Group"]] = BelongsTo(
        foreign_key="group_id", cache_config=_CACHE)


class AsyncUserGroup(CompositePKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async User <-> Group association."""
    @classmethod
    def table_name(cls):
        return "user_groups"

    @classmethod
    def primary_key(cls):
        return ("user_id", "group_id")

    user_id: Annotated[int, UseSqlType(IntegerType())]
    group_id: Annotated[int, UseSqlType(IntegerType())]

    c: ClassVar[FieldProxy] = FieldProxy()

    group: ClassVar[AsyncBelongsTo["AsyncGroup"]] = AsyncBelongsTo(
        foreign_key="group_id", cache_config=_CACHE)


@register_source("rbac")
class GroupRole(CompositePKMixin, DefaultTimestampMixin, ActiveRecord):
    """Group <-> Role association (composite PK group_id+role_id)."""
    @classmethod
    def table_name(cls):
        return "group_roles"

    @classmethod
    def primary_key(cls):
        return ("group_id", "role_id")

    group_id: Annotated[int, UseSqlType(IntegerType())]
    role_id: Annotated[int, UseSqlType(IntegerType())]

    #: Joins are deleted with the row they point at: a grant that names a
    #: role or user that no longer exists is not a fact about anything.
    __foreign_keys__ = {
        "group_id": ("groups", "id", "cascade"),
        "role_id": ("roles", "id", "cascade"),
    }

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncGroupRole(CompositePKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async Group <-> Role association."""
    @classmethod
    def table_name(cls):
        return "group_roles"

    @classmethod
    def primary_key(cls):
        return ("group_id", "role_id")

    group_id: Annotated[int, UseSqlType(IntegerType())]
    role_id: Annotated[int, UseSqlType(IntegerType())]

    c: ClassVar[FieldProxy] = FieldProxy()
