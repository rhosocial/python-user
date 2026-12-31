# tests/rhosocial/activerecord_test/rbac/test_rbac_crud.py
"""Sync identity CRUD: user + preset profile, uniqueness, lookup, delete.

Mirrored by test_rbac_crud_async.py.
"""

import pytest

from rhosocial.activerecord.backend.errors import IntegrityError

from rhosocial.user_app.profile import (
    user_info, find_by_username, find_by_email, update_identity, delete_user,
)
from rhosocial.user.models.identity.models import User

from helpers import make_user


class TestSyncCRUD:

    def test_user_and_profile_round_trip(self, sync_db):
        u = make_user("alice", "alice@example.io", display_name="Alice")
        assert u.id is not None
        assert u.created_at is not None

        info = user_info(u)
        assert info.username == "alice"
        assert info.email == "alice@example.io"
        assert info.display_name == "Alice"
        assert info.status == "active"

        update_identity(u, display_name="Alice A.")
        assert user_info(u).display_name == "Alice A."

    def test_duplicate_username_rejected(self, sync_db):
        make_user("alice", "a@example.io")
        with pytest.raises(IntegrityError):
            make_user("alice", "other@example.io")

    def test_duplicate_email_rejected(self, sync_db):
        make_user("alice", "shared@example.io")
        with pytest.raises(IntegrityError):
            make_user("bob", "shared@example.io")

    def test_find_by_username_and_email(self, sync_db):
        make_user("alice", "a@example.io")
        make_user("bob", "b@example.io")

        assert find_by_username("alice").id != find_by_username("bob").id
        assert find_by_email("a@example.io").id == find_by_username("alice").id
        assert find_by_username("nobody") is None

    def test_rename_via_update_identity(self, sync_db):
        make_user("alice", "a@example.io")
        u = find_by_username("alice")
        update_identity(u, username="alice2")
        assert find_by_username("alice2").id == u.id
        assert find_by_username("alice") is None

    def test_delete_user_removes_profile(self, sync_db):
        u = make_user("alice")
        assert User.find_one(u.id) is not None
        delete_user(u)
        assert User.find_one(u.id) is None
        assert find_by_username("alice") is None

    def test_status_round_trip(self, sync_db):
        u = make_user("alice", status="disabled")
        assert user_info(u).status == "disabled"
        update_identity(u, status="active")
        assert user_info(u).status == "active"
