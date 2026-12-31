# src/rhosocial/user/rbac/checker.py
"""RBAC decision engine: PermissionChecker (sync) + AsyncPermissionChecker.

Decision aggregation:
- user's direct roles (UserRole) -> permissions (via eager loading)
- optional: user's groups (UserGroup) + ancestor groups (parent_id walk) ->
  GroupRole -> permissions (RBAC1 inheritance), when ``rbac.groups`` is
  registered;
- deny-precedence: among the effective tier, any "deny" wins;
- instance-level (RBAC2): exact instance_id match overrides the wildcard tier;
- ABAC: permissions whose ``condition`` does not hold are dropped first.

N+1 prevention:
- Direct role chain loaded via ActiveQuery.with_() (single batch-load tree);
- Group-inherited roles use IN-filtered queries, ancestor walk is in-memory;
- ``rbac.rebac`` relations are only available when that optional module was
  imported; calls fail loudly otherwise.
"""

from typing import List, Optional, Set, Tuple

from .cache import TTLCache
from .condition import eval_condition
from ..models.identity.models import User, AsyncUser
from ..models.rbac.models import (
    Permission, AsyncPermission,
    UserRole, AsyncUserRole,
    RolePermission, AsyncRolePermission,
)
from .._sources import SOURCES


def _groups_bound(is_async: bool = False) -> bool:
    """Whether the optional groups module is registered *and* bound.

    Binding matters because sync and async models are configured separately:
    an async-only test/app has the sync ``UserGroup`` unbound, so the sync
    half must not try to use it (and vice versa).
    """
    if "groups" not in SOURCES:
        return False
    from ..models.rbac.groups import UserGroup, AsyncUserGroup
    model = AsyncUserGroup if is_async else UserGroup
    return model.__backend__ is not None


def _rebac_bound(is_async: bool = False) -> bool:
    if "relation_tuples" not in SOURCES:
        return False
    from ..models.rbac.rebac import RelationTuple, AsyncRelationTuple
    model = AsyncRelationTuple if is_async else RelationTuple
    return model.__backend__ is not None


def _condition_ok(p: Permission, resource_attrs: Optional[dict], user) -> bool:
    if p.condition is None:
        return True
    return eval_condition(p.condition, resource_attrs, user)


def _matches(p, action: str, resource: str) -> bool:
    """Whether a permission covers ``(resource, action)``.

    ``"*"`` in either column is a wildcard: the preset ``super_admin`` role
    carries one ``(*, *)`` permission instead of a row per action, so adding a
    new permission does not silently leave the superuser unable to use it.
    """
    return (
        (p.resource == resource or p.resource == "*")
        and (p.action == action or p.action == "*")
    )


def _effective_tier(
    perms: List[Permission], instance: Optional[str],
    resource_attrs: Optional[dict] = None, user=None,
) -> List[Permission]:
    """Pick the effective tier: instance-specific if any, else wildcard.

    Permissions whose ABAC `condition` does not hold are excluded first.
    """
    applicable = [p for p in perms if _condition_ok(p, resource_attrs, user)]
    if instance is not None:
        specific = [p for p in applicable if p.instance_id == instance]
        if specific:
            return specific
        return [p for p in applicable if p.instance_id is None]
    return [p for p in applicable if p.instance_id is None]


def _decide_permissions(
    perms: List[Permission], instance: Optional[str],
    resource_attrs: Optional[dict] = None, user=None,
) -> bool:
    tier = _effective_tier(perms, instance, resource_attrs, user)
    if not tier:
        return False
    if any(p.effect == "deny" for p in tier):
        return False
    return any(p.effect == "allow" for p in tier)


# =========================================================================
# Sync
# =========================================================================

class PermissionChecker:
    """Synchronous RBAC decision engine with TTL cache and audit hook."""

    def __init__(self, ttl_seconds: float = 60.0, on_decision=None) -> None:
        self._cache = TTLCache(ttl_seconds)
        self._on_decision = on_decision

    # -- public API --

    def can(
        self, user: User, action: str, resource: str,
        instance: Optional[str] = None,
        resource_attrs: Optional[dict] = None,
    ) -> bool:
        """Return True iff `user` may perform `action` on `resource`.

        - `instance`: exact instance-level permissions override the wildcard.
        - `resource_attrs`: attribute dict evaluated against ABAC conditions.
        Decisions are cached per (user, action, resource, instance);
        call `invalidate(user_id)` after role/permission mutations.
        """
        attrs_key = (
            tuple(sorted(resource_attrs.items())) if resource_attrs else ()
        )
        key = (user.id, action, resource, instance, attrs_key)
        cached = self._cache.get(key)
        if cached is not None:
            decision, reason = cached, "cache"
            self._audit(user, action, resource, instance, decision, reason)
            return decision
        decision = self._evaluate(user, action, resource, instance,
                                  resource_attrs)
        reason = "granted" if decision else "no matching allow"
        self._cache.set(key, decision)
        self._audit(user, action, resource, instance, decision, reason)
        return decision

    def invalidate(self, user_id: int) -> None:
        """Drop cached decisions for a user (call after role/permission change)."""
        self._cache.invalidate(user_id)

    def _audit(
        self, user: "User | AsyncUser", action, resource, instance, allowed, reason
    ) -> None:
        if self._on_decision is None:
            return
        self._on_decision({
            "user_id": user.id,
            "action": action,
            "resource": resource,
            "instance_id": instance,
            "allowed": allowed,
            "reason": reason,
        })

    def assign_roles_to_users(
        self, user_ids: List[int], role_ids: List[int],
    ) -> int:
        """Bulk-assign roles to users via bulk_create, skipping existing pairs.

        Returns the number of new UserRole rows created.
        """
        if not user_ids or not role_ids:
            return 0
        existing = self._existing_user_role_pairs(user_ids, role_ids)
        new_records = [
            UserRole(user_id=u, role_id=r)
            for u in user_ids
            for r in role_ids
            if (u, r) not in existing
        ]
        if not new_records:
            return 0
        UserRole.bulk_create(new_records)
        for u in user_ids:
            self._cache.invalidate(u)
        return len(new_records)

    def revoke_role(self, user_id: int, role_id: int) -> int:
        """Remove a single user-role assignment (composite PK delete)."""
        links = (
            UserRole.query()
            .where(UserRole.c.user_id == user_id)
            .where(UserRole.c.role_id == role_id)
            .all()
        )
        if not links:
            return 0
        links[0].delete()
        self._cache.invalidate(user_id)
        return 1

    # -- ReBAC (requires rbac.rebac) --

    def can_via_relation(
        self, subject_type: str, subject_id: str,
        relation: str, object_type: str, object_id: str,
    ) -> bool:
        """ReBAC check: direct relation tuple lookup."""
        RelationTuple = _relation_tuple_model(False)
        tuples = (
            RelationTuple.query()
            .where(RelationTuple.c.resource_type == object_type)
            .where(RelationTuple.c.object_id == object_id)
            .where(RelationTuple.c.relation == relation)
            .where(RelationTuple.c.subject_type == subject_type)
            .where(RelationTuple.c.subject_id == subject_id)
            .all()
        )
        return bool(tuples)

    def grant_relation(
        self, object_type: str, object_id: str, relation: str,
        subject_type: str, subject_id: str,
    ) -> None:
        """Create a relation tuple (idempotent — composite PK prevents dupes)."""
        RelationTuple = _relation_tuple_model(False)
        existing = (
            RelationTuple.query()
            .where(RelationTuple.c.resource_type == object_type)
            .where(RelationTuple.c.object_id == object_id)
            .where(RelationTuple.c.relation == relation)
            .where(RelationTuple.c.subject_type == subject_type)
            .where(RelationTuple.c.subject_id == subject_id)
            .all()
        )
        if not existing:
            RelationTuple(
                resource_type=object_type, object_id=object_id,
                relation=relation, subject_type=subject_type,
                subject_id=subject_id,
            ).save()

    def revoke_relation(
        self, object_type: str, object_id: str, relation: str,
        subject_type: str, subject_id: str,
    ) -> int:
        """Delete a relation tuple. Returns number removed (0 or 1)."""
        RelationTuple = _relation_tuple_model(False)
        rows = (
            RelationTuple.query()
            .where(RelationTuple.c.resource_type == object_type)
            .where(RelationTuple.c.object_id == object_id)
            .where(RelationTuple.c.relation == relation)
            .where(RelationTuple.c.subject_type == subject_type)
            .where(RelationTuple.c.subject_id == subject_id)
            .all()
        )
        for row in rows:
            row.delete()
        return len(rows)

    # -- internals (N+1 optimized) --

    def _evaluate(
        self, user: User, action: str, resource: str,
        instance: Optional[str], resource_attrs: Optional[dict] = None,
    ) -> bool:
        # Q1: Eager-load the direct role chain, rooted at the join table.
        user_roles = (
            UserRole.query()
            .with_('role', 'role.role_permissions',
                   'role.role_permissions.permission')
            .where(UserRole.c.user_id == user.id)
            .all()
        )
        perms: List[Permission] = []
        for ur in user_roles:
            role = ur.role()
            if role:
                for rp in role.role_permissions():
                    p = rp.permission()
                    if p and _matches(p, action, resource):
                        perms.append(p)

        # Q2+Q3: Group-inherited roles (only when the module is registered).
        if _groups_bound(False):
            group_role_ids = self._group_inherited_role_ids(user)
            if group_role_ids:
                perms.extend(self._permissions_for_roles(
                    group_role_ids, action, resource))

        return _decide_permissions(perms, instance, resource_attrs, user)

    def _group_inherited_role_ids(self, user: User) -> Set[int]:
        """Role IDs inherited via group membership + ancestor walk."""
        from ..models.rbac.groups import UserGroup, Group, GroupRole

        user_groups = (
            UserGroup.query()
            .where(UserGroup.c.user_id == user.id)
            .all()
        )
        if not user_groups:
            return set()
        direct_group_ids = {ug.group_id for ug in user_groups}

        all_groups = Group.query().all()
        parent_of = {g.id: g.parent_id for g in all_groups}
        expanded = self._walk_ancestors(direct_group_ids, parent_of)
        if not expanded:
            return set()

        group_roles = (
            GroupRole.query()
            .where(GroupRole.c.group_id.in_(list(expanded)))
            .all()
        )
        return {gr.role_id for gr in group_roles}

    @staticmethod
    def _walk_ancestors(direct_ids: Set[int], parent_of: dict) -> Set[int]:
        """Walk parent_id upward from direct_ids (in-memory, no DB)."""
        result: Set[int] = set()
        stack = list(direct_ids)
        while stack:
            gid = stack.pop()
            if gid in result:
                continue
            result.add(gid)
            parent = parent_of.get(gid)
            if parent is not None:
                stack.append(parent)
        return result

    def _permissions_for_roles(
        self, role_ids: Set[int], action: str, resource: str,
    ) -> List[Permission]:
        if not role_ids:
            return []
        role_perms = (
            RolePermission.query()
            .where(RolePermission.c.role_id.in_(list(role_ids)))
            .all()
        )
        perm_ids = {rp.permission_id for rp in role_perms}
        if not perm_ids:
            return []
        perms = (
            Permission.query()
            .where(Permission.c.id.in_(list(perm_ids)))
            .all()
        )
        return [p for p in perms
                if _matches(p, action, resource)]

    def _existing_user_role_pairs(
        self, user_ids: List[int], role_ids: List[int]
    ) -> Set[Tuple[int, int]]:
        rows = (
            UserRole.query()
            .where(UserRole.c.user_id.in_(user_ids))
            .all()
        )
        wanted_roles = set(role_ids)
        return {
            (r.user_id, r.role_id)
            for r in rows if r.role_id in wanted_roles
        }


def _relation_tuple_model(is_async: bool = False):
    if not _rebac_bound(is_async):
        raise RuntimeError(
            "relation tuples are not available; import "
            "`rhosocial.user.models.rbac.rebac` and bind its models to a backend"
        )
    from ..models.rbac.rebac import RelationTuple, AsyncRelationTuple
    return AsyncRelationTuple if is_async else RelationTuple


# =========================================================================
# Async (symmetric API; every method awaits DB I/O)
# =========================================================================

class AsyncPermissionChecker:
    """Asynchronous RBAC decision engine with TTL cache and audit hook."""

    def __init__(self, ttl_seconds: float = 60.0, on_decision=None) -> None:
        self._cache = TTLCache(ttl_seconds)
        self._on_decision = on_decision

    async def can(
        self, user: AsyncUser, action: str, resource: str,
        instance: Optional[str] = None,
        resource_attrs: Optional[dict] = None,
    ) -> bool:
        attrs_key = (
            tuple(sorted(resource_attrs.items())) if resource_attrs else ()
        )
        key = (user.id, action, resource, instance, attrs_key)
        cached = self._cache.get(key)
        if cached is not None:
            decision, reason = cached, "cache"
            self._audit(user, action, resource, instance, decision, reason)
            return decision
        decision = await self._evaluate(user, action, resource, instance,
                                        resource_attrs)
        reason = "granted" if decision else "no matching allow"
        self._cache.set(key, decision)
        self._audit(user, action, resource, instance, decision, reason)
        return decision

    def invalidate(self, user_id: int) -> None:
        self._cache.invalidate(user_id)

    def _audit(
        self, user: "User | AsyncUser", action, resource, instance, allowed, reason
    ) -> None:
        if self._on_decision is None:
            return
        self._on_decision({
            "user_id": user.id,
            "action": action,
            "resource": resource,
            "instance_id": instance,
            "allowed": allowed,
            "reason": reason,
        })

    async def assign_roles_to_users(
        self, user_ids: List[int], role_ids: List[int],
    ) -> int:
        if not user_ids or not role_ids:
            return 0
        existing = await self._existing_user_role_pairs(user_ids, role_ids)
        new_records = [
            AsyncUserRole(user_id=u, role_id=r)
            for u in user_ids
            for r in role_ids
            if (u, r) not in existing
        ]
        if not new_records:
            return 0
        await AsyncUserRole.bulk_create(new_records)
        for u in user_ids:
            self._cache.invalidate(u)
        return len(new_records)

    async def revoke_role(self, user_id: int, role_id: int) -> int:
        link = await (
            AsyncUserRole.query()
            .where(AsyncUserRole.c.user_id == user_id)
            .where(AsyncUserRole.c.role_id == role_id)
            .all()
        )
        if not link:
            return 0
        await link[0].delete()
        self._cache.invalidate(user_id)
        return 1

    async def can_via_relation(
        self, subject_type: str, subject_id: str,
        relation: str, object_type: str, object_id: str,
    ) -> bool:
        RelationTuple = _relation_tuple_model(True)
        tuples = await (
            RelationTuple.query()
            .where(RelationTuple.c.resource_type == object_type)
            .where(RelationTuple.c.object_id == object_id)
            .where(RelationTuple.c.relation == relation)
            .where(RelationTuple.c.subject_type == subject_type)
            .where(RelationTuple.c.subject_id == subject_id)
            .all()
        )
        return bool(tuples)

    async def grant_relation(
        self, object_type: str, object_id: str, relation: str,
        subject_type: str, subject_id: str,
    ) -> None:
        RelationTuple = _relation_tuple_model(True)
        existing = await (
            RelationTuple.query()
            .where(RelationTuple.c.resource_type == object_type)
            .where(RelationTuple.c.object_id == object_id)
            .where(RelationTuple.c.relation == relation)
            .where(RelationTuple.c.subject_type == subject_type)
            .where(RelationTuple.c.subject_id == subject_id)
            .all()
        )
        if not existing:
            await RelationTuple(
                resource_type=object_type, object_id=object_id,
                relation=relation, subject_type=subject_type,
                subject_id=subject_id,
            ).save()

    async def revoke_relation(
        self, object_type: str, object_id: str, relation: str,
        subject_type: str, subject_id: str,
    ) -> int:
        RelationTuple = _relation_tuple_model(True)
        rows = await (
            RelationTuple.query()
            .where(RelationTuple.c.resource_type == object_type)
            .where(RelationTuple.c.object_id == object_id)
            .where(RelationTuple.c.relation == relation)
            .where(RelationTuple.c.subject_type == subject_type)
            .where(RelationTuple.c.subject_id == subject_id)
            .all()
        )
        for row in rows:
            await row.delete()
        return len(rows)

    # -- internals (N+1 optimized) --

    async def _evaluate(
        self, user: AsyncUser, action: str, resource: str,
        instance: Optional[str], resource_attrs: Optional[dict] = None,
    ) -> bool:
        user_roles = await (
            AsyncUserRole.query()
            .with_('role', 'role.role_permissions',
                   'role.role_permissions.permission')
            .where(AsyncUserRole.c.user_id == user.id)
            .all()
        )
        perms: List[AsyncPermission] = []
        for ur in user_roles:
            role = await ur.role()
            if role:
                for rp in await role.role_permissions():
                    p = await rp.permission()
                    if p and _matches(p, action, resource):
                        perms.append(p)

        if _groups_bound(True):
            group_role_ids = await self._group_inherited_role_ids(user)
            if group_role_ids:
                perms.extend(await self._permissions_for_roles(
                    group_role_ids, action, resource))

        return _decide_permissions(perms, instance, resource_attrs, user)

    async def _group_inherited_role_ids(self, user: AsyncUser) -> Set[int]:
        from ..models.rbac.groups import AsyncUserGroup, AsyncGroup, AsyncGroupRole

        user_groups = await (
            AsyncUserGroup.query()
            .where(AsyncUserGroup.c.user_id == user.id)
            .all()
        )
        if not user_groups:
            return set()
        direct_group_ids = {ug.group_id for ug in user_groups}

        all_groups = await AsyncGroup.query().all()
        parent_of = {g.id: g.parent_id for g in all_groups}
        expanded = self._walk_ancestors(direct_group_ids, parent_of)
        if not expanded:
            return set()

        group_roles = await (
            AsyncGroupRole.query()
            .where(AsyncGroupRole.c.group_id.in_(list(expanded)))
            .all()
        )
        return {gr.role_id for gr in group_roles}

    @staticmethod
    def _walk_ancestors(direct_ids: Set[int], parent_of: dict) -> Set[int]:
        result: Set[int] = set()
        stack = list(direct_ids)
        while stack:
            gid = stack.pop()
            if gid in result:
                continue
            result.add(gid)
            parent = parent_of.get(gid)
            if parent is not None:
                stack.append(parent)
        return result

    async def _permissions_for_roles(
        self, role_ids: Set[int], action: str, resource: str,
    ) -> List[AsyncPermission]:
        if not role_ids:
            return []
        role_perms = await (
            AsyncRolePermission.query()
            .where(AsyncRolePermission.c.role_id.in_(list(role_ids)))
            .all()
        )
        perm_ids = {rp.permission_id for rp in role_perms}
        if not perm_ids:
            return []
        perms = await (
            AsyncPermission.query()
            .where(AsyncPermission.c.id.in_(list(perm_ids)))
            .all()
        )
        return [p for p in perms
                if _matches(p, action, resource)]

    async def _existing_user_role_pairs(
        self, user_ids: List[int], role_ids: List[int]
    ) -> Set[Tuple[int, int]]:
        rows = await (
            AsyncUserRole.query()
            .where(AsyncUserRole.c.user_id.in_(user_ids))
            .all()
        )
        wanted_roles = set(role_ids)
        return {
            (r.user_id, r.role_id)
            for r in rows if r.role_id in wanted_roles
        }
