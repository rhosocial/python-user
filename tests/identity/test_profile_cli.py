# tests/identity/test_profile_cli.py
"""``rar-user user create`` provisions a login in one step.

The sign-in form asks for a *username*, so the command that creates the account
must accept exactly that name plus a password.  The numeric id stays an
administrative detail: it is what ``--id`` addresses, never a login name.
"""

from __future__ import annotations

import sys
import types

import pytest

from rhosocial.activerecord.backend.impl.sqlite.config import SQLiteConnectionConfig
from rhosocial.user.models.identity.models import User
from rhosocial.user.models.identity.password import PasswordAuth, check_password
from rhosocial.user.models.identity.profile import UserInfo, find_by_username
from rhosocial.user_app.cli import main


@pytest.fixture
def cli_db(tmp_path, monkeypatch):
    db_file = tmp_path / "profile_cli.db"
    module = types.ModuleType("_test_profile_conn")

    def conn():
        return SQLiteConnectionConfig(database=str(db_file))

    module.conn = conn
    monkeypatch.setitem(sys.modules, "_test_profile_conn", module)
    monkeypatch.setenv("RHOSOCIAL_USER_CONNECTION", "_test_profile_conn.conn")
    monkeypatch.delenv("RHOSOCIAL_USER_BACKEND", raising=False)
    monkeypatch.delenv("USER_CONNECTION", raising=False)
    monkeypatch.delenv("USER_BACKEND", raising=False)
    yield str(db_file)


def _run(capsys, *argv) -> tuple[str, str]:
    main(list(argv))
    captured = capsys.readouterr()
    return captured.out, captured.err


class TestOneStepLogin:
    def test_init_creates_the_profile_table(self, cli_db, capsys) -> None:
        out, _ = _run(capsys, "init", "--skip-existing")
        assert "user_infos" in out

    def test_username_and_password_are_enough(self, cli_db, capsys) -> None:
        _run(capsys, "init", "--skip-existing")
        out, err = _run(
            capsys, "user", "create", "--username", "alice", "--password", "secret"
        )

        assert "username=alice" in out
        assert err == ""

        info = UserInfo.query().where(UserInfo.c.username == "alice").all()[0]
        assert info.email == "alice@users.local"
        assert info.status == "active"

        user = User.find_one(info.user_id)
        assert check_password(user, "secret") is True
        assert PasswordAuth.query().count() == 1

    def test_the_login_name_is_the_username_not_the_id(self, cli_db, capsys) -> None:
        _run(capsys, "init", "--skip-existing")
        _run(capsys, "user", "create", "--username", "alice", "--password", "secret")

        assert find_by_username("alice") is not None
        assert find_by_username("1") is None

    def test_an_explicit_address_wins(self, cli_db, capsys) -> None:
        _run(capsys, "init", "--skip-existing")
        _run(
            capsys,
            "user",
            "create",
            "--username",
            "alice",
            "--email",
            "alice@example.io",
        )
        info = UserInfo.query().where(UserInfo.c.username == "alice").all()[0]
        assert info.email == "alice@example.io"

    def test_a_duplicate_username_is_a_failure(self, cli_db, capsys) -> None:
        _run(capsys, "init", "--skip-existing")
        _run(capsys, "user", "create", "--username", "alice", "--password", "secret")
        with pytest.raises(SystemExit) as exitinfo:
            main(["user", "create", "--username", "alice", "--password", "other"])
        assert exitinfo.value.code == 1

    def test_the_listing_shows_the_login_name(self, cli_db, capsys) -> None:
        _run(capsys, "init", "--skip-existing")
        _run(capsys, "user", "create", "--username", "alice", "--password", "secret")
        out, _ = _run(capsys, "user", "list")
        assert "alice" in out and "alice@users.local" in out


class TestProfileRowIsTheAccount:
    """Without a profile row the account is not active and cannot sign in."""

    def test_show_says_a_profile_less_account_cannot_sign_in(
        self, cli_db, capsys
    ) -> None:
        _run(capsys, "init", "--skip-existing")
        user = User()
        user.save()

        out, _ = _run(capsys, "user", "show", "--id", str(user.id))

        assert "(no profile row)" in out
        assert "not-active" in out
        assert "sign in" in out
