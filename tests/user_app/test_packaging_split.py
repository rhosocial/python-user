# tests/user_app/test_packaging_split.py
"""The published library must not carry the default application.

Two distributions live in one repository: ``rhosocial-user`` (published, only
``rhosocial.user``) and ``rhosocial-user-app`` (unpublished, ``rhosocial.user_app``
under ``apps/user_app``). The split is a packaging fact, so it is asserted on the
metadata rather than on any runtime object.
"""

import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
LIBRARY_PYPROJECT = REPO_ROOT / "pyproject.toml"
APP_ROOT = REPO_ROOT / "apps" / "user_app"
APP_PYPROJECT = APP_ROOT / "pyproject.toml"


def _load(path: Path) -> dict:
    with path.open("rb") as stream:
        return tomllib.load(stream)


def test_library_declares_no_application_entry_point():
    project = _load(LIBRARY_PYPROJECT)["project"]
    scripts = project.get("scripts", {})
    assert "rar-user" not in scripts
    assert not any("user_app" in target for target in scripts.values())


def test_library_has_no_app_extra():
    project = _load(LIBRARY_PYPROJECT)["project"]
    assert "app" not in project.get("optional-dependencies", {})


def test_library_ships_no_application_package_data():
    tool = _load(LIBRARY_PYPROJECT)["tool"]
    package_data = tool.get("setuptools", {}).get("package-data", {})
    assert not any("user_app" in package for package in package_data)
    assert tool["setuptools"]["packages"]["find"]["where"] == ["src"]


def test_application_declares_the_entry_point():
    project = _load(APP_PYPROJECT)["project"]
    assert project["name"] == "rhosocial-user-app"
    assert project["scripts"]["rar-user"] == "rhosocial.user_app.cli:main"


def test_application_depends_on_the_library():
    project = _load(APP_PYPROJECT)["project"]
    names = [
        requirement.split("[")[0].split()[0] for requirement in project["dependencies"]
    ]
    assert "rhosocial-user" in names


def test_application_package_lives_under_apps():
    package_root = APP_ROOT / "src" / "rhosocial" / "user_app"
    assert (package_root / "__init__.py").is_file()
    assert not (REPO_ROOT / "src" / "rhosocial" / "user_app").exists()


def test_application_finds_packages_in_its_own_src():
    tool = _load(APP_PYPROJECT)["tool"]["setuptools"]
    assert tool["packages"]["find"]["where"] == ["src"]
    assert tool["packages"]["find"]["namespaces"] is True
