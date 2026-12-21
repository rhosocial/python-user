# tests/user_app/test_packaging_split.py
"""One distribution ships the framework and the local app, not the shell.

The repository keeps the Keycloak-backed shell for deployments that use it,
but ``rhosocial-user`` is a single distribution: ``rhosocial.user.*`` plus the
self-contained ``rhosocial.user.app.local``. The split is a packaging fact, so
it is asserted on the metadata and the source tree rather than on a runtime
object.
"""

import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PYPROJECT = REPO_ROOT / "pyproject.toml"


def _load() -> dict:
    with PYPROJECT.open("rb") as stream:
        return tomllib.load(stream)


def test_the_distribution_carries_the_local_application_entry_point():
    project = _load()["project"]
    assert project["name"] == "rhosocial-user"
    assert project["scripts"]["rar-user"] == "rhosocial.user.app.local.cli:main"


def test_the_local_web_stack_is_an_optional_extra():
    extras = _load()["project"]["optional-dependencies"]
    assert {"fastapi", "uvicorn", "jinja2", "babel"} <= {
        requirement.split(">")[0].split("[")[0] for requirement in extras["local"]
    }


def test_the_agentplane_shell_is_excluded_from_the_wheel():
    find = _load()["tool"]["setuptools"]["packages"]["find"]
    assert find["where"] == ["src"]
    assert "rhosocial.user.app.agentplane*" in find["exclude"]


def test_the_local_templates_and_catalogues_ship_as_package_data():
    package_data = _load()["tool"]["setuptools"]["package-data"]
    shipped = package_data["rhosocial.user.app.local"]
    assert "templates/*.html" in shipped
    assert "static/*" in shipped
    assert "locales/*/LC_MESSAGES/*.po" in shipped


def test_the_single_distribution_requires_python_310():
    assert _load()["project"]["requires-python"] == ">=3.10"


def test_the_retired_second_application_package_is_gone():
    assert not (REPO_ROOT / "apps" / "user_app").exists()
    assert not (REPO_ROOT / "src" / "rhosocial" / "user_app").exists()


def test_the_local_application_lives_under_the_user_namespace():
    root = REPO_ROOT / "src" / "rhosocial" / "user" / "app"
    assert (root / "local" / "__init__.py").is_file()
    assert (root / "agentplane" / "__init__.py").is_file()
