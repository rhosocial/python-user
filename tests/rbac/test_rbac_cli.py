# tests/rhosocial/activerecord_test/rbac/test_rbac_cli.py
"""rar-user CLI tests: grammar, FQN contract, deployment flow."""

import sys
import types

import pytest

from rhosocial.activerecord.backend.impl.sqlite.config import (
    SQLiteConnectionConfig,
)
from rhosocial.user.app.local.cli import build_parser, main


@pytest.fixture
def cli_db(tmp_path, monkeypatch):
    """File-backed SQLite exposed through an injected named-connection FQN.

    A real file (not :memory:) so separate `main()` invocations share state —
    this is what makes the end-to-end deployment flow meaningful.
    """
    db_file = tmp_path / "cli_e2e.db"
    mod = types.ModuleType("_test_cli_conn")

    def conn():
        return SQLiteConnectionConfig(database=str(db_file))

    mod.conn = conn
    monkeypatch.setitem(sys.modules, "_test_cli_conn", mod)
    monkeypatch.setenv("USER_CONNECTION", "_test_cli_conn.conn")
    monkeypatch.delenv("USER_BACKEND", raising=False)
    yield str(db_file)


def run(capsys, *argv):
    main(list(argv))
    return capsys.readouterr().out


class TestGrammar:

    def test_top_level_commands(self):
        parser = build_parser()
        choices = set()
        for a in parser._actions:
            if a.choices:
                choices.update(a.choices.keys())
        assert {"init", "schema", "user", "role", "permission",
                "sample", "check", "matrix"} <= choices

    def test_bare_group_requires_subcommand(self):
        with pytest.raises(SystemExit) as e:
            main(["user"])
        assert e.value.code == 2


class TestFQNContract:

    def test_missing_fqns_exit_2(self, monkeypatch, capsys):
        monkeypatch.delenv("USER_CONNECTION", raising=False)
        monkeypatch.delenv("USER_BACKEND", raising=False)
        with pytest.raises(SystemExit) as e:
            main(["check", "--user", "1", "--action", "read",
                  "--resource", "doc"])
        assert e.value.code == 2
        assert "FQN" in capsys.readouterr().err

    def test_env_connection_used(self, cli_db, capsys):
        out = run(capsys, "schema", "show")
        assert "[rbac]" in out and "users" in out


class TestDeploymentFlow:

    def test_init_then_full_flow(self, cli_db, capsys):
        out = run(capsys, "init", "--skip-existing", "--no-seed")
        assert "created" in out and "users" in out
        out = run(capsys, "init", "--skip-existing", "--no-seed")
        assert "skipped" in out

        out = run(capsys, "schema", "show")
        for domain in ("identity", "rbac"):
            assert f"[{domain}]" in out

        out = run(capsys, "user", "create", "--username", "alice",
                  "--email", "a@x.io", "--password", "pw12345")
        assert "Created user" in out

        run(capsys, "role", "create", "--name", "admin")
        run(capsys, "role", "assign", "--user", "1", "--role", "1")
        run(capsys, "permission", "grant", "--role", "1",
            "--resource", "doc", "--action", "read")

        out = run(capsys, "check", "--user", "1",
                  "--action", "read", "--resource", "doc", "--explain")
        assert "ALLOW" in out
        assert "role=admin" in out

        out = run(capsys, "check", "--user", "1",
                  "--action", "write", "--resource", "doc")
        assert "DENY" in out

    def test_matrix_output(self, cli_db, capsys):
        run(capsys, "init", "--skip-existing", "--no-seed")
        run(capsys, "user", "create", "--username", "alice",
            "--email", "a@x.io")
        run(capsys, "role", "create", "--name", "admin")
        run(capsys, "role", "assign", "--user", "1", "--role", "1")
        out = run(capsys, "matrix")
        assert "Permission Matrix" in out
        assert "alice" in out

    def test_init_seeds_the_preset_roles_by_default(self, cli_db, capsys):
        out = run(capsys, "init", "--skip-existing")
        assert "seeded" in out and "roles=" in out

        roles = run(capsys, "role", "list")
        for name in ("super_admin", "identity_admin", "group_admin",
                     "auditor", "user"):
            assert name in roles

    def test_no_seed_leaves_the_definitions_empty(self, cli_db, capsys):
        out = run(capsys, "init", "--skip-existing", "--no-seed")
        assert "seeded" not in out
        assert "(no roles)" in run(capsys, "role", "list")

    def test_sample_seed_populates_the_demo_organisation(self, cli_db, capsys):
        run(capsys, "init", "--skip-existing")

        out = run(capsys, "sample", "seed")
        assert "users=10" in out
        assert "groups=7" in out
        assert "relations=2" in out

        users = run(capsys, "user", "list")
        assert "platform.lead" in users and "alice" in users

        out = run(capsys, "sample", "seed")
        assert "users=0" in out and "groups=0" in out
