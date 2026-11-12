# src/rhosocial/user/rbac/policy.py
"""Policy export/import — JSON interchange with Casbin-style models.

``export_policy(backend)`` serialises the RBAC state (roles, permissions,
role-permission links, user-role assignments, and — when their modules are
registered — groups and relation tuples) into a plain dict that can be
dumped to JSON. ``import_policy()`` restores it into a live backend.

The JSON structure is deliberately close to Casbin's ``p`` / ``g`` policy
lines, enabling interop with the Casbin ecosystem::

    {
      "roles": [{"id": 1, "name": "admin"}],
      "permissions": [
        {"id": 1, "name": "read_doc", "resource": "doc", "action": "read",
         "effect": "allow"}
      ],
      "role_permissions": [{"role": "admin", "permission": "read_doc"}],
      "user_roles": [{"user": "alice", "role": "admin"}],
      "groups": [{"id": 1, "name": "staff", "parent_id": null}],
      "user_groups": [{"user": "alice", "group": "staff"}],
      "group_roles": [{"group": "staff", "role": "admin"}],
      "relation_tuples": ["doc:42#viewer@user:7"]
    }
"""

from typing import Any, Dict

from ..identity.models import User
from .._ddl import TABLE_BUILDERS
from .models import Role, Permission, UserRole, RolePermission


def _bind(backend, models) -> None:
    for m in models:
        m.__backend__ = backend


def _usernames() -> Dict[int, str]:
    """User id -> username when the example profile table is registered."""
    if "user_infos" not in TABLE_BUILDERS:
        return {}
    from ..identity.profile import UserInfo
    return {i.user_id: i.username for i in UserInfo.query().all()}


def export_policy(backend) -> Dict[str, Any]:
    """Export the whole RBAC policy to a JSON-serialisable dict."""
    models = [User, Role, Permission, UserRole, RolePermission]
    _bind(backend, models)

    roles = Role.query().all()
    perms = Permission.query().all()
    role_by_id = {r.id: r.name for r in roles}
    perm_by_id = {p.id: p.name for p in perms}
    user_by_id = _usernames()

    rps = RolePermission.query().all()
    urs = UserRole.query().all()

    policy: Dict[str, Any] = {
        "roles": [{"id": r.id, "name": r.name} for r in roles],
        "permissions": [
            {"id": p.id, "name": p.name, "resource": p.resource,
             "action": p.action, "effect": p.effect}
            for p in perms
        ],
        "role_permissions": [
            {"role": role_by_id.get(rp.role_id, str(rp.role_id)),
             "permission": perm_by_id.get(rp.permission_id,
                                          str(rp.permission_id))}
            for rp in rps
        ],
        "user_roles": [
            {"user": user_by_id.get(ur.user_id, str(ur.user_id)),
             "role": role_by_id.get(ur.role_id, str(ur.role_id))}
            for ur in urs
        ],
    }

    if "groups" in TABLE_BUILDERS:
        from .groups import Group, UserGroup, GroupRole
        _bind(backend, [Group, UserGroup, GroupRole])
        groups = Group.query().all()
        group_by_id = {g.id: g.name for g in groups}
        policy["groups"] = [
            {"id": g.id, "name": g.name, "parent_id": g.parent_id}
            for g in groups
        ]
        policy["user_groups"] = [
            {"user": user_by_id.get(ug.user_id, str(ug.user_id)),
             "group": group_by_id.get(ug.group_id, str(ug.group_id))}
            for ug in UserGroup.query().all()
        ]
        policy["group_roles"] = [
            {"group": group_by_id.get(gr.group_id, str(gr.group_id)),
             "role": role_by_id.get(gr.role_id, str(gr.role_id))}
            for gr in GroupRole.query().all()
        ]

    if "relation_tuples" in TABLE_BUILDERS:
        from .rebac import RelationTuple
        _bind(backend, [RelationTuple])
        policy["relation_tuples"] = [
            f"{t.resource_type}:{t.object_id}#{t.relation}@"
            f"{t.subject_type}:{t.subject_id}"
            for t in RelationTuple.query().all()
        ]

    return policy


def import_policy(
    backend, policy: Dict[str, Any], *,
    create_missing_users: bool = False,
) -> Dict[str, int]:
    """Import a policy dict into a live backend.

    Args:
        backend: configured backend.
        policy: dict from ``export_policy()`` (names are matched; missing
                roles/permissions/groups are created on the fly).
        create_missing_users: also create users referenced by ``user_roles``
                (requires the example profile module).

    Returns:
        Counts of created entities.
    """
    models = [User, Role, Permission, UserRole, RolePermission]
    _bind(backend, models)

    counts = {"roles": 0, "permissions": 0, "users": 0,
              "role_permissions": 0, "user_roles": 0,
              "groups": 0, "user_groups": 0, "group_roles": 0,
              "relation_tuples": 0}

    role_map = {r.name: r.id for r in Role.query().all()}
    for entry in policy.get("roles", []):
        name = entry["name"]
        if name not in role_map:
            r = Role(name=name, description=entry.get("description"))
            r.save()
            role_map[name] = r.id
            counts["roles"] += 1

    perm_map = {p.name: p.id for p in Permission.query().all()}
    for entry in policy.get("permissions", []):
        name = entry.get("name") or f"{entry['action']}_{entry['resource']}"
        if name not in perm_map:
            p = Permission(name=name, resource=entry["resource"],
                           action=entry["action"],
                           effect=entry.get("effect", "allow"),
                           instance_id=entry.get("instance_id"),
                           condition=entry.get("condition"))
            p.save()
            perm_map[name] = p.id
            counts["permissions"] += 1

    for link in policy.get("role_permissions", []):
        rid = role_map.get(link["role"])
        pid = perm_map.get(link["permission"])
        if rid and pid:
            exists = RolePermission.query().where(
                RolePermission.c.role_id == rid).where(
                RolePermission.c.permission_id == pid).all()
            if not exists:
                RolePermission(role_id=rid, permission_id=pid).save()
                counts["role_permissions"] += 1

    user_map: Dict[str, int] = {}
    if "user_infos" in TABLE_BUILDERS:
        from ..identity.profile import UserInfo
        UserInfo.__backend__ = backend
        user_map = {i.username: i.user_id for i in UserInfo.query().all()}

    for assign in policy.get("user_roles", []):
        username = assign["user"]
        if username not in user_map:
            if not create_missing_users or "user_infos" not in TABLE_BUILDERS:
                continue
            from ..identity.profile import create_user
            user = create_user(username, f"{username}@imported.local")
            user_map[username] = user.id
            counts["users"] += 1
        rid = role_map.get(assign["role"])
        uid = user_map[username]
        if rid and uid:
            exists = UserRole.query().where(
                UserRole.c.user_id == uid).where(
                UserRole.c.role_id == rid).all()
            if not exists:
                UserRole(user_id=uid, role_id=rid).save()
                counts["user_roles"] += 1

    if "groups" in TABLE_BUILDERS:
        from .groups import Group, UserGroup, GroupRole
        _bind(backend, [Group, UserGroup, GroupRole])
        group_map = {g.name: g.id for g in Group.query().all()}
        for entry in policy.get("groups", []):
            name = entry["name"]
            if name not in group_map:
                g = Group(name=name, parent_id=entry.get("parent_id"))
                g.save()
                group_map[name] = g.id
                counts["groups"] += 1
        for link in policy.get("group_roles", []):
            gid = group_map.get(link["group"])
            rid = role_map.get(link["role"])
            if gid and rid:
                exists = GroupRole.query().where(
                    GroupRole.c.group_id == gid).where(
                    GroupRole.c.role_id == rid).all()
                if not exists:
                    GroupRole(group_id=gid, role_id=rid).save()
                    counts["group_roles"] += 1
        for link in policy.get("user_groups", []):
            uid = user_map.get(link["user"])
            gid = group_map.get(link["group"])
            if uid and gid:
                exists = UserGroup.query().where(
                    UserGroup.c.user_id == uid).where(
                    UserGroup.c.group_id == gid).all()
                if not exists:
                    UserGroup(user_id=uid, group_id=gid).save()
                    counts["user_groups"] += 1

    if "relation_tuples" in TABLE_BUILDERS:
        from .rebac import RelationTuple
        RelationTuple.__backend__ = backend
        for tup in policy.get("relation_tuples", []):
            try:
                obj_part, rest = tup.split("#", 1)
                relation, subj_part = rest.split("@", 1)
                object_type, object_id = obj_part.split(":", 1)
                subject_type, subject_id = subj_part.split(":", 1)
            except ValueError:
                continue
            exists = RelationTuple.query().where(
                RelationTuple.c.resource_type == object_type).where(
                RelationTuple.c.object_id == object_id).where(
                RelationTuple.c.relation == relation).where(
                RelationTuple.c.subject_type == subject_type).where(
                RelationTuple.c.subject_id == subject_id).all()
            if not exists:
                RelationTuple(
                    resource_type=object_type, object_id=object_id,
                    relation=relation, subject_type=subject_type,
                    subject_id=subject_id,
                ).save()
                counts["relation_tuples"] += 1

    return counts
