# tests/user_app/test_identity_cli.py
"""``rar-user user activate|deactivate``: the status command revokes sessions.

The command is the operator's reach into a deployment, so its effect is tested
through the same objects a request would use: the epoch on the account row and
the verifier that reads it.  File-backed SQLite through an injected named
connection, so several ``main()`` invocations share one database.
"""

from __future__ import annotations

import sys
import types

import pytest

from rhosocial.activerecord.backend.impl.sqlite.config import SQLiteConnectionConfig
from rhosocial.user.models.identity.models import User
from rhosocial.user.models.identity.password import PasswordAuth, check_password
from rhosocial.user.identity.session import (
    LocalSessionCodec,
    LocalSessionVerifier,
    UserAccountSource,
)
from rhosocial.user_app.cli import main
from rhosocial.user_app.profile import UserInfo

SECRET = "cli-epoch-secret"


@pytest.fixture
def cli_db(tmp_path, monkeypatch):
    db_file = tmp_path / "identity_cli.db"
    module = types.ModuleType("_test_identity_conn")

    def conn():
        return SQLiteConnectionConfig(database=str(db_file))

    module.conn = conn
    monkeypatch.setitem(sys.modules, "_test_identity_conn", module)
    monkeypatch.setenv("RHOSOCIAL_USER_CONNECTION", "_test_identity_conn.conn")
    monkeypatch.delenv("RHOSOCIAL_USER_BACKEND", raising=False)
    monkeypatch.delenv("USER_CONNECTION", raising=False)
    monkeypatch.delenv("USER_BACKEND", raising=False)
    yield str(db_file)


def _run(capsys, *argv) -> tuple[str, str]:
    main(list(argv))
    captured = capsys.readouterr()
    return captured.out, captured.err


def _deploy(capsys) -> None:
    _run(capsys, "init", "--skip-existing")
    _run(
        capsys, "user", "create", "--username", "alice",
        "--email", "alice@example.io", "--password", "pw-one",
    )


def _epoch(user_id: int) -> int:
    return int(User.find_one(user_id).session_epoch)


def _cookie(user_id: int, epoch: int) -> str:
    return LocalSessionCodec.encode(
        subject=str(user_id), session_epoch=epoch, secret=SECRET, ttl_seconds=300
    )


def _verifier() -> LocalSessionVerifier:
    return LocalSessionVerifier(SECRET, UserAccountSource(status_model=UserInfo))


class TestStatusCommands:
    def test_the_commands_still_report_what_they_did(self, cli_db, capsys) -> None:
        _deploy(capsys)

        out, _ = _run(capsys, "user", "deactivate", "--id", "1")
        assert "status=disabled" in out
        assert UserInfo.find_one(1).status == "disabled"

        out, _ = _run(capsys, "user", "activate", "--id", "1")
        assert "status=active" in out
        assert UserInfo.find_one(1).status == "active"

    def test_a_disable_then_an_enable_revokes_the_cookie_twice(
        self, cli_db, capsys
    ) -> None:
        _deploy(capsys)
        issued_under = _epoch(1)  # creation provisions no credential rotation
        cookie = _cookie(1, issued_under)
        verifier = _verifier()
        assert verifier.verify(cookie) is not None

        _run(capsys, "user", "deactivate", "--id", "1")
        assert _epoch(1) == issued_under + 1
        assert verifier.verify(cookie) is None

        _run(capsys, "user", "activate", "--id", "1")
        assert _epoch(1) == issued_under + 2
        # The command no longer bumps "once on disable only": enabling is a
        # transition too, so the pre-disable cookie stays dead.
        assert verifier.verify(cookie) is None
        assert verifier.verify(_cookie(1, issued_under + 2)) is not None

    def test_a_repeated_status_command_moves_nothing(self, cli_db, capsys) -> None:
        _deploy(capsys)
        before = _epoch(1)
        cookie = _cookie(1, before)
        verifier = _verifier()
        assert verifier.verify(cookie) is not None

        _run(capsys, "user", "activate", "--id", "1")
        assert _epoch(1) == before
        assert verifier.verify(cookie) is not None

        _run(capsys, "user", "deactivate", "--id", "1")
        after_disable = _epoch(1)
        _run(capsys, "user", "deactivate", "--id", "1")
        assert _epoch(1) == after_disable == before + 1

    def test_an_unknown_user_is_a_failure(self, cli_db, capsys) -> None:
        _deploy(capsys)
        with pytest.raises(SystemExit) as exitinfo:
            main(["user", "deactivate", "--id", "999"])
        assert exitinfo.value.code == 1
        assert "not found" in capsys.readouterr().err


class TestCreateCommand:
    """``user create --password`` is the library's one-transaction helper."""

    def test_the_provisioned_credential_signs_in(self, cli_db, capsys) -> None:
        _deploy(capsys)
        assert check_password(User.find_one(1), "pw-one") is True
        assert PasswordAuth.query().count() == 1

    def test_a_failed_credential_write_leaves_no_account(
        self, cli_db, capsys, monkeypatch
    ) -> None:
        """The old two-step flow committed the account before hashing failed."""
        _run(capsys, "init", "--skip-existing")

        from rhosocial.user.models.identity import password as password_module

        def refuse(_secret):
            raise RuntimeError("hash refused")

        monkeypatch.setattr(password_module, "hash_secret", refuse)

        with pytest.raises(SystemExit) as exitinfo:
            main([
                "user", "create", "--username", "ghost",
                "--email", "ghost@example.io", "--password", "pw",
            ])

        assert exitinfo.value.code == 1
        assert "Error creating user" in capsys.readouterr().err
        assert User.query().count() == 0
        assert UserInfo.query().count() == 0
        assert PasswordAuth.query().count() == 0
