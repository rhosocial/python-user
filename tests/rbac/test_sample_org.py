# tests/rbac/test_sample_org.py
"""The reference application's sample organisation is complete and idempotent."""

from rhosocial.user.models.identity.models import User
from rhosocial.user.rbac.checker import PermissionChecker
from rhosocial.user.models.rbac.groups import Group
from rhosocial.user.models.rbac.rebac import RelationTuple
from rhosocial.user_app.profile import find_by_username
from rhosocial.user_app.sample import (
    SAMPLE_GROUPS,
    SAMPLE_USERS,
    seed_sample_organization,
)


def _groups():
    return {group.name: group for group in Group.query().all()}


def test_the_sample_creates_the_whole_organisation(sync_db):
    report = seed_sample_organization(sync_db)

    assert report.users == len(SAMPLE_USERS)
    assert report.groups == len(SAMPLE_GROUPS)
    assert report.relations == 2
    assert report.contacts == 10
    assert report.sensitive == 2
    assert report.social_accounts == 4
    assert report.memberships > 0
    assert report.user_roles > 0
    assert report.group_roles == len(SAMPLE_GROUPS)


def test_a_second_run_creates_nothing(sync_db):
    seed_sample_organization(sync_db)

    report = seed_sample_organization(sync_db)

    assert report.as_dict() == {
        "users": 0,
        "groups": 0,
        "user_roles": 0,
        "group_roles": 0,
        "memberships": 0,
        "relations": 0,
        "contacts": 0,
        "sensitive": 0,
        "social_accounts": 0,
        "skipped": [],
    }


def test_groups_nest_and_inherit(sync_db):
    seed_sample_organization(sync_db)
    groups = _groups()

    assert groups["engineering"].parent_id == groups["platform"].id
    assert groups["contractors"].parent_id == groups["engineering"].id


def test_the_super_admin_holds_the_wildcard(sync_db):
    seed_sample_organization(sync_db)
    root = find_by_username("root")

    assert PermissionChecker().can(root, "anything", "anywhere") is True


def test_domain_admins_are_scoped_to_their_group(sync_db):
    seed_sample_organization(sync_db)
    groups = _groups()
    lead = find_by_username("platform.lead")
    checker = PermissionChecker()

    assert checker.can_via_relation(
        "user", str(lead.id), "admin", "group", str(groups["platform"].id)
    )
    assert not checker.can_via_relation(
        "user", str(lead.id), "admin", "group", str(groups["support"].id)
    )


def test_regular_users_are_plain_members(sync_db):
    seed_sample_organization(sync_db)
    alice = find_by_username("alice")
    checker = PermissionChecker()

    assert checker.can(alice, "read", "user.self")
    assert not checker.can(alice, "read", "user.users")


def test_relation_tuples_are_stored(sync_db):
    seed_sample_organization(sync_db)
    tuples = RelationTuple.query().all()

    assert len(tuples) == 2
    assert {row.resource_type for row in tuples} == {"group"}
    assert {row.relation for row in tuples} == {"admin"}
    assert all(User.find_one(int(row.subject_id)) is not None for row in tuples)


def test_the_cli_exposes_the_sample_seed_command():
    from rhosocial.user_app.cli import build_parser

    args = build_parser().parse_args(["sample", "seed"])

    assert args.command == "sample.seed"
    assert callable(args.func)
