# tests/user_app/test_cli.py
"""CLI shell tests: the same ActionSpecs render as commands.

The async CLI shell drives its own event loop, so these tests run on the
single loop owned by ``cli_env`` (shared with the database setup).
"""

from io import StringIO

from rhosocial.agentplane.shell.cli.async_ import AsyncCliShell


def _shell(application, env):
    out, err = StringIO(), StringIO()
    shell = AsyncCliShell(
        prog="rar-user-app",
        out=out,
        err=err,
        run_async=env.loop.run_until_complete,
    ).register(application)
    return shell, out, err


def test_user_list(cli_env, application, operator_token):
    shell, out, _ = _shell(application, cli_env)
    code = shell.execute(["--token", operator_token, "user", "list"])
    assert code == 0
    assert "alice" in out.getvalue()


def test_missing_token_exits_unauthorized(cli_env, application):
    shell, out, err = _shell(application, cli_env)
    code = shell.execute(["user", "list"])
    assert code == 3
    assert out.getvalue() == ""
    assert "unauthorized" in err.getvalue()


def test_role_assign(cli_env, application, operator_token):
    shell, out, _ = _shell(application, cli_env)
    code = shell.execute(
        [
            "--token",
            operator_token,
            "role",
            "assign",
            "--user-id",
            str(cli_env.ids["user_id"]),
            "--role-id",
            str(cli_env.ids["role_id"]),
        ]
    )
    assert code == 0
    assert "'created': 1" in out.getvalue()


def test_user_disable(cli_env, application, operator_token):
    shell, out, _ = _shell(application, cli_env)
    code = shell.execute(
        [
            "--token",
            operator_token,
            "user",
            "disable",
            "--user-id",
            str(cli_env.ids["user_id"]),
        ]
    )
    assert code == 0
    assert "disabled" in out.getvalue()
