# src/rhosocial/user/app/local/sample.py
"""A sample organisation for the reference application.

The dataset is deliberately small but representative:

- one global super administrator;
- domain administrators whose capability comes from a role and whose scope
  comes from a relation tuple (``group:<id>#admin@user:<id>``);
- regular users, some with explicit roles and some inheriting a role from a
  group;
- nested groups, so RBAC1 inheritance has something to show;
- an auditor and a security group.

Seeding is idempotent: an existing user, group, membership, role assignment or
relation tuple is left alone. Nothing is deleted or overwritten, so the command
is safe to rerun after new sample entries are added.

This is demo data, not a deployment default. Run it explicitly::

    rar-user sample seed
"""

from dataclasses import dataclass, field
from typing import Optional, Tuple

from rhosocial.user.identity.models import User
from rhosocial.user.rbac.defaults import seed_default_rbac
from rhosocial.user.rbac.groups import Group, GroupRole, UserGroup
from rhosocial.user.rbac.models import Role, UserRole
from rhosocial.user.rbac.rebac import RelationTuple

from .contacts import UserContact, UserSensitive, UserSocialAccount
from .profile import UserInfo, create_user, find_by_username

__all__ = [
    "SAMPLE_GROUPS",
    "SAMPLE_USERS",
    "SAMPLE_CONTACTS",
    "SAMPLE_SOCIAL_ACCOUNTS",
    "SAMPLE_GROUP_ADMINS",
    "SampleSeedReport",
    "seed_sample_organization",
]


@dataclass(frozen=True)
class SampleGroup:
    """One group in the sample tree; parents must appear before children."""

    name: str
    roles: Tuple[str, ...] = ()
    parent: Optional[str] = None


@dataclass(frozen=True)
class SampleUser:
    """One sample account and the roles/groups it starts with."""

    username: str
    email: str
    display_name: str
    roles: Tuple[str, ...] = ()
    groups: Tuple[str, ...] = ()


@dataclass(frozen=True)
class SampleGroupAdmin:
    """A scoped group administrator: role plus relation tuple."""

    username: str
    group: str
    relation: str = "admin"


@dataclass(frozen=True)
class SampleContact:
    """Phone plus the optional sensitive fields of one sample user."""

    username: str
    phone: str
    phone_verified: bool = True
    national_id: Optional[str] = None
    address: Optional[str] = None


@dataclass(frozen=True)
class SampleSocialAccount:
    """A registered handle; it does not authenticate anyone."""

    username: str
    provider: str
    handle: str
    display_name: Optional[str] = None


#: Phone numbers are fictional and use reserved-looking ranges only.
SAMPLE_CONTACTS: Tuple[SampleContact, ...] = (
    SampleContact(
        "root",
        "13800000001",
        national_id="110101199001010011",
        address="北京市朝阳区示例路 1 号",
    ),
    SampleContact("identity.admin", "13800000002"),
    SampleContact("platform.lead", "13800000003"),
    SampleContact("support.lead", "13800000004"),
    SampleContact("support.agent", "13800000005", phone_verified=False),
    SampleContact("finance.operator", "13800000006"),
    SampleContact("security.auditor", "13800000007"),
    SampleContact(
        "alice",
        "13800000008",
        national_id="110101199202020022",
        address="上海市浦东新区示例路 2 号",
    ),
    SampleContact("bob", "13800000009"),
    SampleContact("contractor", "13800000010"),
)

SAMPLE_SOCIAL_ACCOUNTS: Tuple[SampleSocialAccount, ...] = (
    SampleSocialAccount("alice", "github", "alice-chen", "Alice Chen"),
    SampleSocialAccount("bob", "wechat", "bob_patel", "Bob Patel"),
    SampleSocialAccount(
        "platform.lead", "microsoft", "platform.lead@example.io", "Platform Lead"
    ),
    SampleSocialAccount(
        "identity.admin",
        "google",
        "identity.admin@example.io",
        "Identity Administrator",
    ),
)


#: Groups are listed parents-first.
SAMPLE_GROUPS: Tuple[SampleGroup, ...] = (
    SampleGroup("platform", roles=("user",)),
    SampleGroup("engineering", roles=("user",), parent="platform"),
    SampleGroup("contractors", roles=("user",), parent="engineering"),
    SampleGroup("identity", roles=("identity_admin",)),
    SampleGroup("support", roles=("user",)),
    SampleGroup("finance", roles=("user",)),
    SampleGroup("security", roles=("auditor",)),
)

SAMPLE_USERS: Tuple[SampleUser, ...] = (
    SampleUser(
        "root",
        "root@example.io",
        "Root Operator",
        roles=("super_admin",),
    ),
    SampleUser(
        "identity.admin",
        "identity.admin@example.io",
        "Identity Administrator",
        roles=("identity_admin",),
        groups=("identity",),
    ),
    SampleUser(
        "platform.lead",
        "platform.lead@example.io",
        "Platform Lead",
        roles=("group_admin",),
        groups=("platform",),
    ),
    SampleUser(
        "support.lead",
        "support.lead@example.io",
        "Support Lead",
        roles=("group_admin",),
        groups=("support",),
    ),
    SampleUser(
        "support.agent",
        "support.agent@example.io",
        "Support Agent",
        groups=("support",),
    ),
    SampleUser(
        "finance.operator",
        "finance.operator@example.io",
        "Finance Operator",
        groups=("finance",),
    ),
    SampleUser(
        "security.auditor",
        "security.auditor@example.io",
        "Security Auditor",
        roles=("auditor",),
        groups=("security",),
    ),
    SampleUser(
        "alice",
        "alice@example.io",
        "Alice Chen",
        groups=("engineering",),
    ),
    SampleUser(
        "bob",
        "bob@example.io",
        "Bob Patel",
        groups=("engineering",),
    ),
    SampleUser(
        "contractor",
        "contractor@example.io",
        "Casey Contractor",
        groups=("contractors",),
    ),
)

#: Group administrators need both the capability (role) and the scope (tuple).
SAMPLE_GROUP_ADMINS: Tuple[SampleGroupAdmin, ...] = (
    SampleGroupAdmin("platform.lead", "platform"),
    SampleGroupAdmin("support.lead", "support"),
)


@dataclass
class SampleSeedReport:
    """What the run created; zero means it was already present."""

    users: int = 0
    groups: int = 0
    user_roles: int = 0
    group_roles: int = 0
    memberships: int = 0
    relations: int = 0
    contacts: int = 0
    sensitive: int = 0
    social_accounts: int = 0
    skipped: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "users": self.users,
            "groups": self.groups,
            "user_roles": self.user_roles,
            "group_roles": self.group_roles,
            "memberships": self.memberships,
            "relations": self.relations,
            "contacts": self.contacts,
            "sensitive": self.sensitive,
            "social_accounts": self.social_accounts,
            "skipped": list(self.skipped),
        }


def _bind(backend) -> None:
    for model in (
        User,
        UserInfo,
        Group,
        UserGroup,
        GroupRole,
        Role,
        UserRole,
        RelationTuple,
        UserContact,
        UserSensitive,
        UserSocialAccount,
    ):
        model.__backend__ = backend


def _find_group(name: str) -> Optional[Group]:
    rows = Group.query().where(Group.c.name == name).all()
    return rows[0] if rows else None


def _find_role(name: str) -> Optional[Role]:
    rows = Role.query().where(Role.c.name == name).all()
    return rows[0] if rows else None


def _has_user_role(user_id: int, role_id: int) -> bool:
    return bool(
        UserRole.query()
        .where(UserRole.c.user_id == user_id)
        .where(UserRole.c.role_id == role_id)
        .all()
    )


def _has_group_role(group_id: int, role_id: int) -> bool:
    return bool(
        GroupRole.query()
        .where(GroupRole.c.group_id == group_id)
        .where(GroupRole.c.role_id == role_id)
        .all()
    )


def _has_membership(user_id: int, group_id: int) -> bool:
    return bool(
        UserGroup.query()
        .where(UserGroup.c.user_id == user_id)
        .where(UserGroup.c.group_id == group_id)
        .all()
    )


def _has_relation(admin: SampleGroupAdmin, group_id: int, user_id: int) -> bool:
    return bool(
        RelationTuple.query()
        .where(RelationTuple.c.resource_type == "group")
        .where(RelationTuple.c.object_id == str(group_id))
        .where(RelationTuple.c.relation == admin.relation)
        .where(RelationTuple.c.subject_type == "user")
        .where(RelationTuple.c.subject_id == str(user_id))
        .all()
    )


def seed_sample_organization(backend) -> SampleSeedReport:
    """Create the sample organisation; existing rows are left untouched.

    The default RBAC roles must exist first; they are seeded idempotently here
    so the command works after a bare ``rar-user init`` as well.
    """
    _bind(backend)
    seed_default_rbac(backend)

    report = SampleSeedReport()

    groups = {}
    for spec in SAMPLE_GROUPS:
        group = _find_group(spec.name)
        if group is None:
            group = Group(
                name=spec.name,
                parent_id=groups[spec.parent].id if spec.parent else None,
            )
            group.save()
            report.groups += 1
        groups[spec.name] = group

    for spec in SAMPLE_USERS:
        user = find_by_username(spec.username)
        if user is None:
            user = create_user(
                spec.username, spec.email, display_name=spec.display_name
            )
            report.users += 1
        for role_name in spec.roles:
            role = _find_role(role_name)
            if role is None:
                report.skipped.append(f"role:{role_name}")
                continue
            if not _has_user_role(user.id, role.id):
                UserRole(user_id=user.id, role_id=role.id).save()
                report.user_roles += 1
        for group_name in spec.groups:
            group = groups[group_name]
            if not _has_membership(user.id, group.id):
                UserGroup(user_id=user.id, group_id=group.id).save()
                report.memberships += 1

    for spec in SAMPLE_GROUPS:
        group = groups[spec.name]
        for role_name in spec.roles:
            role = _find_role(role_name)
            if role is None:
                report.skipped.append(f"role:{role_name}")
                continue
            if not _has_group_role(group.id, role.id):
                GroupRole(group_id=group.id, role_id=role.id).save()
                report.group_roles += 1

    for admin in SAMPLE_GROUP_ADMINS:
        user = find_by_username(admin.username)
        if user is None:
            report.skipped.append(f"user:{admin.username}")
            continue
        group = groups[admin.group]
        if not _has_relation(admin, group.id, user.id):
            RelationTuple(
                resource_type="group",
                object_id=str(group.id),
                relation=admin.relation,
                subject_type="user",
                subject_id=str(user.id),
            ).save()
            report.relations += 1

    for spec in SAMPLE_CONTACTS:
        user = find_by_username(spec.username)
        if user is None:
            report.skipped.append(f"user:{spec.username}")
            continue
        rows = UserContact.query().where(UserContact.c.user_id == user.id).all()
        if not rows:
            UserContact(
                user_id=user.id,
                phone=spec.phone,
                phone_verified=spec.phone_verified,
            ).save()
            report.contacts += 1
        if spec.national_id or spec.address:
            rows = UserSensitive.query().where(UserSensitive.c.user_id == user.id).all()
            if not rows:
                UserSensitive(
                    user_id=user.id,
                    national_id=spec.national_id,
                    address=spec.address,
                ).save()
                report.sensitive += 1

    for spec in SAMPLE_SOCIAL_ACCOUNTS:
        user = find_by_username(spec.username)
        if user is None:
            report.skipped.append(f"user:{spec.username}")
            continue
        rows = (
            UserSocialAccount.query()
            .where(UserSocialAccount.c.user_id == user.id)
            .where(UserSocialAccount.c.provider == spec.provider)
            .all()
        )
        if not rows:
            UserSocialAccount(
                user_id=user.id,
                provider=spec.provider,
                handle=spec.handle,
                display_name=spec.display_name,
            ).save()
            report.social_accounts += 1

    return report
