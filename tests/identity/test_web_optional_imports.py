# tests/identity/test_web_optional_imports.py
"""The library imports without the web extra installed.

The login surface is a *reusable* component of a dependency-free core: a
deployment that only wants the identity models and the token verifier must not
be forced to install FastAPI, Jinja2, Babel, the design system or the framework.
This runs the import in a fresh interpreter whose import machinery refuses those
distributions, which also proves the blocker works before it proves the
library's independence.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]
SRC = HERE / "src"
APPS = HERE / "apps" / "user_app" / "src"

#: Distributions nobody promised to the core.
BLOCKED = ("fastapi", "starlette", "jinja2", "babel", "mcp",
           "rhosocial.webui", "rhosocial.agentplane")

PROBE = """
import importlib
import sys

BLOCKED = %r


class Blocker:
    def find_spec(self, fullname, path=None, target=None):
        for blocked in BLOCKED:
            if fullname == blocked or fullname.startswith(blocked + "."):
                raise ImportError("blocked import: " + fullname)
        return None


sys.meta_path.insert(0, Blocker())

MODULES = (
    "rhosocial.user.identity",
    "rhosocial.user.identity.session",
    "rhosocial.user.models.identity.token",
    "rhosocial.user.identity.web",
    "rhosocial.user.identity.web.surface",
    "rhosocial.user.identity.web.catalogue",
    "rhosocial.user.identity.web.locale",
    "rhosocial.user.identity.web.templates",
    "rhosocial.user.identity.web.csrf",
    "rhosocial.user.identity.web.seams",
)
for name in MODULES:
    importlib.import_module(name)

try:
    import fastapi  # noqa: F401
except ImportError:
    pass
else:
    raise SystemExit("the guard did not block fastapi; the test would be vacuous")

from rhosocial.user.identity.web import (
    LocalLoginCookie,
    LocalLoginCsrf,
    LocalLoginLocale,
    LocalLoginSurface,
)


class Users:
    async def find_user(self, username):
        return None


class Passwords:
    async def check(self, user, password):
        return False

    async def refuse(self, password):
        return None


class Accounts:
    async def load(self, subject):
        return None


try:
    LocalLoginSurface(
        usernames=Users(), passwords=Passwords(), accounts=Accounts(),
        secret="s",
        cookie=LocalLoginCookie(
            name="c", secure=False, samesite="lax", path="/", max_age=60
        ),
        csrf=LocalLoginCsrf(
            cookie_name="csrf_token", form_field="csrf_token",
            same_site="lax", secure=False,
        ),
        templates=".",
        base_template="base.html",
        locale=LocalLoginLocale(cookie_name="RHOSOCIAL_LOCALE"),
    )
except ImportError as exc:
    if "fastapi" not in str(exc):
        raise SystemExit("unexpected error: " + str(exc))
else:
    raise SystemExit("the surface built a router without fastapi")

print("imported")
""" % (BLOCKED,)


def _environment() -> dict:
    env = os.environ.copy()
    parts = [str(SRC), str(APPS), env.get("PYTHONPATH", "")]
    env["PYTHONPATH"] = os.pathsep.join(part for part in parts if part)
    return env


def test_the_library_imports_without_any_web_distribution() -> None:
    """Importing is free; constructing a surface asks for the web extra."""
    result = subprocess.run(
        [sys.executable, "-c", PROBE],
        capture_output=True,
        text=True,
        env=_environment(),
        timeout=120,
    )

    assert result.returncode == 0, result.stderr
    assert "imported" in result.stdout
