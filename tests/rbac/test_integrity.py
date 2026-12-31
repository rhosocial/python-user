# tests/user_app/test_integrity.py
"""``rar-user integrity`` reports what the data layer cannot prevent.

Most dangling references are now impossible (foreign keys). The polymorphic
``relation_tuples`` table is the exception: its ``object_id`` is a string, so
the check has to live somewhere, and this is where.
"""

from __future__ import annotations

from types import SimpleNamespace

from rhosocial.user_app.cli.integrity import missing_values, scan


def test_missing_values_reports_only_real_dangling_references() -> None:
    rows = [
        SimpleNamespace(user_id=1),
        SimpleNamespace(user_id=2),
        SimpleNamespace(user_id=None),
        SimpleNamespace(user_id=2),
    ]

    assert missing_values(rows, "user_id", {1}) == [2]


def test_a_fresh_schema_has_nothing_to_report(sync_db) -> None:
    assert scan() == []


def test_a_relation_tuple_without_its_group_is_reported(sync_db) -> None:
    from rhosocial.user.models.rbac.rebac import RelationTuple

    RelationTuple(
        resource_type="group",
        object_id="999999",
        relation="admin",
        subject_type="user",
        subject_id="1",
    ).save()

    assert scan() == [("relation_tuples.object_id", ["999999"])]
