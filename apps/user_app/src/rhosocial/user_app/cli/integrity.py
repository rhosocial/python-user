# apps/user_app/src/rhosocial/user_app/cli/integrity.py
"""``rar-user integrity`` -- rows that point at something that is not there.

Foreign keys make most of these states impossible at the data layer; this
command is the residual check for the references a foreign key cannot express
(the polymorphic ``relation_tuples``) and the audit trail for databases created
before the constraints existed. It reports counts, prints the first few
offenders, and exits non-zero when anything is found.
"""

import sys
from typing import Any, Iterable, Sequence

from ._common import resolve_backend


def missing_values(rows: Iterable[Any], column: str, known: Iterable[Any]) -> list:
    """Distinct values of *column* that are not in *known*, sorted.

    A ``None`` foreign key is not a dangling reference: the column is optional
    by declaration, and the database already enforces that.
    """
    known_set = set(known)
    return sorted(
        {
            getattr(row, column)
            for row in rows
            if getattr(row, column) is not None and getattr(row, column) not in known_set
        }
    )


def _ids(model: Any) -> set:
    return {row.id for row in model.query().all()}


def _checks() -> Sequence[tuple[str, Any, str, Any]]:
    from rhosocial.user.models.identity.federation import ExternalIdentity
    from rhosocial.user.models.identity.models import User
    from rhosocial.user.models.identity.password import PasswordAuth
    from rhosocial.user.models.rbac.groups import Group, GroupRole, UserGroup
    from rhosocial.user.models.rbac.models import Permission, Role, RolePermission, UserRole
    from rhosocial.user_app.break_glass import BreakGlassRequest
    from rhosocial.user_app.contacts import (
        UserContact,
        UserSensitive,
        UserSocialAccount,
    )
    from rhosocial.user_app.preferences import UserPreferences
    from rhosocial.user_app.profile import UserInfo
    from rhosocial.user_app.sync_outbox import SyncEvent

    return (
        ("user_roles.user_id", UserRole, "user_id", User),
        ("user_roles.role_id", UserRole, "role_id", Role),
        ("role_permissions.role_id", RolePermission, "role_id", Role),
        ("role_permissions.permission_id", RolePermission, "permission_id", Permission),
        ("group_roles.group_id", GroupRole, "group_id", Group),
        ("group_roles.role_id", GroupRole, "role_id", Role),
        ("user_groups.user_id", UserGroup, "user_id", User),
        ("user_groups.group_id", UserGroup, "group_id", Group),
        ("groups.parent_id", Group, "parent_id", Group),
        ("external_identities.user_id", ExternalIdentity, "user_id", User),
        ("password_auths.user_id", PasswordAuth, "user_id", User),
        ("user_infos.user_id", UserInfo, "user_id", User),
        ("app_user_preferences.user_id", UserPreferences, "user_id", User),
        ("app_user_contacts.user_id", UserContact, "user_id", User),
        ("app_user_sensitive.user_id", UserSensitive, "user_id", User),
        ("app_user_social_accounts.user_id", UserSocialAccount, "user_id", User),
        ("app_sync_events.user_id", SyncEvent, "user_id", User),
        ("app_break_glass_requests.user_id", BreakGlassRequest, "user_id", User),
    )


def _relation_tuple_orphans() -> list:
    """Group relation tuples whose object names no group.

    ``object_id`` is a string because the table is polymorphic, so no foreign
    key can protect it: this is the check that has to exist.
    """
    from rhosocial.user.models.rbac.groups import Group
    from rhosocial.user.models.rbac.rebac import RelationTuple

    groups = {str(row.id) for row in Group.query().all()}
    rows = (
        RelationTuple.query()
        .where(RelationTuple.c.resource_type == "group")
        .all()
    )
    return sorted(
        {
            row.object_id
            for row in rows
            if row.object_id is not None and str(row.object_id) not in groups
        }
    )


def scan() -> list[tuple[str, list]]:
    """Every dangling reference, as ``(label, offending values)`` pairs."""
    findings: list[tuple[str, list]] = []
    for label, model, column, target in _checks():
        offenders = missing_values(model.query().all(), column, _ids(target))
        if offenders:
            findings.append((label, offenders))
    orphans = _relation_tuple_orphans()
    if orphans:
        findings.append(("relation_tuples.object_id", orphans))
    return findings


def run(args) -> None:
    """Print the report; exit 1 when something dangles."""
    resolve_backend(args)
    findings = scan()
    if not findings:
        print("ok: no dangling references")
        return
    for label, offenders in findings:
        sample = ", ".join(str(value) for value in offenders[:5])
        more = "" if len(offenders) <= 5 else f" (+{len(offenders) - 5} more)"
        print(f"{label}: {len(offenders)} dangling -> {sample}{more}")
    print(
        "Delete dependants through `rar-user` (role/group delete, user "
        "deactivate) instead of removing the parent row."
    )
    sys.exit(1)


__all__: Sequence[str] = ("missing_values", "scan", "run")
