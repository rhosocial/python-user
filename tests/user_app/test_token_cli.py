# tests/user_app/test_token_cli.py
"""``rar-user token``: mint once, store only the digest, revoke afterwards.

File-backed SQLite through an injected named connection, so several ``main()``
invocations share one database — the same shape the deployment flow has.
"""

from __future__ import annotations

import hashlib
import sys
import types

import pytest

from rhosocial.activerecord.backend.impl.sqlite.config import SQLiteConnectionConfig
from rhosocial.user.models.identity.token import LocalToken
from rhosocial.user_app.cli import main


@pytest.fixture
def cli_db(tmp_path, monkeypatch):
    db_file = tmp_path / "token_cli.db"
    module = types.ModuleType("_test_token_conn")

    def conn():
        return SQLiteConnectionConfig(database=str(db_file))

    module.conn = conn
    monkeypatch.setitem(sys.modules, "_test_token_conn", module)
    monkeypatch.setenv("RHOSOCIAL_USER_CONNECTION", "_test_token_conn.conn")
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
    _run(capsys, "user", "create", "--username", "alice", "--email", "alice@example.io")


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class TestIssue:
    def test_the_token_is_printed_once_and_only_its_digest_is_stored(
        self, cli_db, capsys
    ) -> None:
        _deploy(capsys)
        out, err = _run(
            capsys, "token", "issue", "--user", "1",
            "--scope", "user.self:read,ghat.runs:read",
            "--expires", "7d",
        )

        token = out.strip()
        assert token and " " not in token
        assert "id=" in err and "scopes=" in err
        assert "expires_at=" in err

        rows = LocalToken.query().all()
        assert len(rows) == 1
        assert rows[0].token_hash == _digest(token)
        assert rows[0].scopes == "ghat.runs:read user.self:read"
        assert rows[0].user_id == 1
        assert rows[0].expires_at is not None
        assert token not in {value for value in rows[0].__dict__.values()
                             if isinstance(value, str)}

    def test_two_issues_do_not_repeat(self, cli_db, capsys) -> None:
        _deploy(capsys)
        first, _ = _run(capsys, "token", "issue", "--user", "1", "--scope", "a:read")
        second, _ = _run(capsys, "token", "issue", "--user", "1", "--scope", "a:read")
        assert first != second
        assert LocalToken.query().count() == 2

    def test_no_expiry_means_no_expiry(self, cli_db, capsys) -> None:
        _deploy(capsys)
        _run(capsys, "token", "issue", "--user", "1", "--scope", "a:read")
        assert LocalToken.query().all()[0].expires_at is None

    def test_an_unknown_user_is_a_failure(self, cli_db, capsys) -> None:
        _deploy(capsys)
        with pytest.raises(SystemExit) as exitinfo:
            main(["token", "issue", "--user", "999", "--scope", "a:read"])
        assert exitinfo.value.code == 1
        assert "not found" in capsys.readouterr().err

    def test_an_unparseable_expiry_is_a_usage_error(self, cli_db, capsys) -> None:
        _deploy(capsys)
        with pytest.raises(SystemExit) as exitinfo:
            main(["token", "issue", "--user", "1", "--scope", "a:read",
                  "--expires", "soon"])
        assert exitinfo.value.code == 2
        assert "duration" in capsys.readouterr().err

    def test_a_profile_less_account_gets_no_token(self, cli_db, capsys) -> None:
        """Verification would refuse it, so the mint is refused up front."""
        from rhosocial.user.models.identity.models import User

        _run(capsys, "init", "--skip-existing")
        user = User()
        user.save()

        with pytest.raises(SystemExit) as exitinfo:
            main(["token", "issue", "--user", str(user.id), "--scope", "a:read"])

        assert exitinfo.value.code == 1
        err = capsys.readouterr().err
        assert "no profile row" in err and "mint refused" in err
        assert LocalToken.query().count() == 0

    def test_a_disabled_account_gets_no_token(self, cli_db, capsys) -> None:
        _deploy(capsys)
        _run(capsys, "user", "deactivate", "--id", "1")

        with pytest.raises(SystemExit) as exitinfo:
            main(["token", "issue", "--user", "1", "--scope", "a:read"])

        assert exitinfo.value.code == 1
        err = capsys.readouterr().err
        assert "disabled" in err and "mint refused" in err
        assert LocalToken.query().count() == 0


class TestRevoke:
    def test_revoking_by_the_row_id(self, cli_db, capsys) -> None:
        _deploy(capsys)
        token, _ = _run(capsys, "token", "issue", "--user", "1", "--scope", "a:read")
        row = LocalToken.query().all()[0]

        out, _ = _run(capsys, "token", "revoke", "--id", str(row.id))
        assert "revoked 1" in out
        assert LocalToken.find_one(row.id).revoked_at is not None
        assert token.strip()

    def test_revoking_by_the_raw_token(self, cli_db, capsys) -> None:
        _deploy(capsys)
        token, _ = _run(capsys, "token", "issue", "--user", "1", "--scope", "a:read")
        out, _ = _run(capsys, "token", "revoke", "--token", token.strip())
        assert "revoked 1" in out

    def test_an_unknown_token_is_a_failure(self, cli_db, capsys) -> None:
        _deploy(capsys)
        with pytest.raises(SystemExit) as exitinfo:
            main(["token", "revoke", "--token", "nope"])
        assert exitinfo.value.code == 1
        assert "no matching token" in capsys.readouterr().err

    def test_revoke_needs_an_identifier(self, cli_db, capsys) -> None:
        _deploy(capsys)
        with pytest.raises(SystemExit) as exitinfo:
            main(["token", "revoke"])
        assert exitinfo.value.code == 2
        assert "needs --id or --token" in capsys.readouterr().err


class TestList:
    def test_the_listing_shows_state_but_never_the_token(self, cli_db, capsys) -> None:
        _deploy(capsys)
        token, _ = _run(capsys, "token", "issue", "--user", "1", "--scope", "a:read")
        out, _ = _run(capsys, "token", "list")

        assert "user=1" in out
        assert "active" in out
        assert "a:read" in out
        assert token.strip() not in out
        assert _digest(token.strip()) not in out

    def test_an_empty_listing_says_so(self, cli_db, capsys) -> None:
        _deploy(capsys)
        out, _ = _run(capsys, "token", "list")
        assert "(no tokens)" in out
