# src/rhosocial/user/app/local/cli/rbac.py
"""RBAC commands: roles, permissions, check, matrix."""

import sys

from rhosocial.user.app.local.profile import UserInfo
from rhosocial.user.identity.models import User
from rhosocial.user.rbac.checker import PermissionChecker
from rhosocial.user.rbac.models import Permission, Role, RolePermission, UserRole

from ._common import resolve_backend


def _username_map() -> dict:
    return {i.user_id: i.username for i in UserInfo.query().all()}


def cmd_role_create(args):
    resolve_backend(args)
    existing = Role.query().where(Role.c.name == args.name).all()
    if existing:
        print(f"Role {args.name!r} already exists (id={existing[0].id})")
        return
    r = Role(name=args.name, description=args.description)
    r.save()
    print(f"Created role id={r.id} name={r.name}")


def cmd_role_delete(args):
    resolve_backend(args)
    from rhosocial.user.app.local.management import delete_role

    try:
        result = delete_role(args.id)
    except (LookupError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    print(
        f"Deleted role id={args.id}: user_roles={result['user_roles']} "
        f"group_roles={result['group_roles']} "
        f"role_permissions={result['role_permissions']}"
    )


def cmd_role_list(args):
    resolve_backend(args)
    roles = Role.query().all()
    if not roles:
        print("(no roles)")
        return
    for r in roles:
        desc = f"\t{r.description}" if r.description else ""
        print(f"{r.id}\t{r.name}{desc}")


def cmd_role_assign(args):
    resolve_backend(args)
    existing = (
        UserRole.query()
        .where(UserRole.c.user_id == args.user)
        .where(UserRole.c.role_id == args.role)
        .all()
    )
    if existing:
        print(f"Already assigned: user={args.user} role={args.role}")
        return
    UserRole(user_id=args.user, role_id=args.role).save()
    print(f"Assigned role={args.role} to user={args.user}")


def cmd_role_revoke(args):
    resolve_backend(args)
    from rhosocial.user.app.local.management import revoke_role

    try:
        result = revoke_role(args.user, args.role)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    print(
        f"Revoked {result['removed']} assignment(s): user={args.user} "
        f"role={args.role}"
    )


def _find_permission(resource: str, action: str, instance=None):
    q = (
        Permission.query()
        .where(Permission.c.resource == resource)
        .where(Permission.c.action == action)
    )
    if instance is not None:
        q = q.where(Permission.c.instance_id == instance)
    return q.all()


def cmd_permission_grant(args):
    resolve_backend(args)
    perms = _find_permission(args.resource, args.action, args.instance)
    if perms:
        p = perms[0]
    else:
        name = args.name or f"{args.action}_{args.resource}"
        p = Permission(
            name=name,
            resource=args.resource,
            action=args.action,
            effect=args.effect,
            instance_id=args.instance,
            condition=args.condition,
        )
        p.save()
    existing = (
        RolePermission.query()
        .where(RolePermission.c.role_id == args.role)
        .where(RolePermission.c.permission_id == p.id)
        .all()
    )
    if not existing:
        RolePermission(role_id=args.role, permission_id=p.id).save()
    print(f"Granted {args.action}:{args.resource} to role={args.role}")


def cmd_permission_revoke(args):
    resolve_backend(args)
    perms = _find_permission(args.resource, args.action, args.instance)
    if not perms:
        print(f"Permission {args.action}:{args.resource} not found")
        return
    for rp in (
        RolePermission.query()
        .where(RolePermission.c.role_id == args.role)
        .where(RolePermission.c.permission_id == perms[0].id)
        .all()
    ):
        rp.delete()
    print(f"Revoked {args.action}:{args.resource} from role={args.role}")


def cmd_permission_list(args):
    resolve_backend(args)
    perms = Permission.query().all()
    if not perms:
        print("(no permissions)")
        return
    for p in perms:
        extra = []
        if p.instance_id:
            extra.append(f"instance={p.instance_id}")
        if p.condition:
            extra.append(f"condition={p.condition}")
        suffix = ("  " + " ".join(extra)) if extra else ""
        print(f"{p.id}\t{p.effect}\t{p.action}:{p.resource}{suffix}")


def _explain(user, action: str, resource: str) -> list:
    """Return the effective permissions that granted (or denied) the decision."""
    lines = []
    for ur in UserRole.query().where(UserRole.c.user_id == user.id).all():
        role = Role.find_one(ur.role_id)
        if role is None:
            continue
        for rp in (
            RolePermission.query().where(RolePermission.c.role_id == role.id).all()
        ):
            p = Permission.find_one(rp.permission_id)
            if p and p.resource == resource and p.action == action:
                lines.append(f"role={role.name} effect={p.effect} " f"name={p.name}")
    return lines


def cmd_check(args):
    resolve_backend(args)
    u = User.find_one(args.user)
    if u is None:
        print(f"User id={args.user} not found", file=sys.stderr)
        sys.exit(1)
    checker = PermissionChecker()
    result = checker.can(u, args.action, args.resource, instance=args.instance)
    print(
        f"{'ALLOW' if result else 'DENY'}: user={args.user} "
        f"action={args.action} resource={args.resource}"
    )
    if args.explain:
        for line in _explain(u, args.action, args.resource):
            print(f"  {line}")


def cmd_group_delete(args):
    resolve_backend(args)
    from rhosocial.user.app.local.management import delete_group

    try:
        result = delete_group(args.id)
    except (LookupError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    print(
        f"Deleted group id={args.id}: user_groups={result['user_groups']} "
        f"group_roles={result['group_roles']} "
        f"relation_tuples={result['relation_tuples']}"
    )


def cmd_matrix(args):
    resolve_backend(args)
    users = UserInfo.query().all()
    roles = Role.query().all()
    perms = Permission.query().all()

    print("\n=== Permission Matrix ===\n")

    print("User-Role assignments:")
    for i in users:
        urs = UserRole.query().where(UserRole.c.user_id == i.user_id).all()
        names = [r.name for ur in urs for r in roles if r.id == ur.role_id]
        print(f"  {i.username} ({i.user_id}): {', '.join(names) or '(none)'}")

    print("\nRole-Permission assignments:")
    for r in roles:
        rps = RolePermission.query().where(RolePermission.c.role_id == r.id).all()
        names = [
            f"{p.action}:{p.resource}"
            for rp in rps
            for p in perms
            if p.id == rp.permission_id
        ]
        print(f"  {r.name} ({r.id}): {', '.join(names) or '(none)'}")

    print()


def register(role_group, permission_group, group_group):
    # role -------------------------------------------------------------
    sub = role_group.add_subparsers()

    sp = sub.add_parser("create", help="Create a role")
    sp.add_argument("--name", required=True)
    sp.add_argument("--description", default=None)
    sp.set_defaults(func=cmd_role_create)

    sp = sub.add_parser("list", help="List roles")
    sp.set_defaults(func=cmd_role_list)

    sp = sub.add_parser("delete", help="Delete a role and its links")
    sp.add_argument("--id", type=int, required=True)
    sp.set_defaults(func=cmd_role_delete)

    sp = sub.add_parser("assign", help="Assign a role to a user")
    sp.add_argument("--user", type=int, required=True)
    sp.add_argument("--role", type=int, required=True)
    sp.set_defaults(func=cmd_role_assign)

    sp = sub.add_parser("revoke", help="Revoke a role from a user")
    sp.add_argument("--user", type=int, required=True)
    sp.add_argument("--role", type=int, required=True)
    sp.set_defaults(func=cmd_role_revoke)

    # group ------------------------------------------------------------
    sub = group_group.add_subparsers()
    sp = sub.add_parser("delete", help="Delete an empty group and its links")
    sp.add_argument("--id", type=int, required=True)
    sp.set_defaults(func=cmd_group_delete)

    # permission -------------------------------------------------------
    sub = permission_group.add_subparsers()

    sp = sub.add_parser("grant", help="Grant a permission to a role")
    sp.add_argument("--role", type=int, required=True)
    sp.add_argument("--resource", required=True)
    sp.add_argument("--action", required=True)
    sp.add_argument("--instance", default=None)
    sp.add_argument("--effect", default="allow", choices=("allow", "deny"))
    sp.add_argument(
        "--condition", default=None, help='ABAC clause, e.g. "owner_id==user.id"'
    )
    sp.add_argument("--name", default=None)
    sp.set_defaults(func=cmd_permission_grant)

    sp = sub.add_parser("revoke", help="Revoke a permission from a role")
    sp.add_argument("--role", type=int, required=True)
    sp.add_argument("--resource", required=True)
    sp.add_argument("--action", required=True)
    sp.add_argument("--instance", default=None)
    sp.set_defaults(func=cmd_permission_revoke)

    sp = sub.add_parser("list", help="List permissions")
    sp.set_defaults(func=cmd_permission_list)
