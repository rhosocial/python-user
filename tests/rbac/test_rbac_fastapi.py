# tests/rhosocial/activerecord_test/rbac/test_rbac_fastapi.py
"""FastAPI integration tests (skipped when fastapi/httpx are not installed).

Auth is simulated by a middleware that stashes the User on request.state
(the same contract real authentication middleware fulfills).
"""

import pytest

fastapi = pytest.importorskip("fastapi")
httpx = pytest.importorskip("httpx")

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from rhosocial.user.models.rbac.models import (  # noqa: E402
    UserRole,
)
from rhosocial.user.rbac.checker import PermissionChecker  # noqa: E402
from rhosocial.user.rbac.fastapi import require_permission  # noqa: E402
from rhosocial.user_app.profile import find_by_username  # noqa: E402

from helpers import make_user, make_role, grant  # noqa: E402


def _setup():
    allowed = make_user("alice")
    denied = make_user("bob")
    r = make_role("admin")
    grant(r, "user", "delete")
    UserRole(user_id=allowed.id, role_id=r.id).save()
    return allowed, denied


class TestSyncFastAPI:
    def test_require_permission_allows_and_denies(self, sync_db_mt):
        allowed, denied = _setup()

        app = FastAPI()
        app.state.permission_checker = PermissionChecker()

        @app.middleware("http")
        def fake_auth(request: Request, call_next):
            username = request.headers.get("x-user", "")
            user = find_by_username(username)
            request.state.user = user
            return call_next(request)

        @app.delete("/users/{user_id}",
                    dependencies=[require_permission("delete", "user")])
        def delete_user(user_id: int):
            return {"deleted": user_id}

        client = TestClient(app)
        assert client.delete(
            f"/users/{allowed.id}", headers={"x-user": "alice"}
        ).status_code == 200
        assert client.delete(
            f"/users/{denied.id}", headers={"x-user": "bob"}
        ).status_code == 403

    def test_require_permission_401_without_user(self, sync_db_mt):
        app = FastAPI()
        app.state.permission_checker = PermissionChecker()

        @app.middleware("http")
        def no_auth(request: Request, call_next):
            request.state.user = None
            return call_next(request)

        @app.get("/me", dependencies=[require_permission("read", "user")])
        def me():
            return {"ok": True}

        client = TestClient(app)
        assert client.get("/me").status_code == 401
