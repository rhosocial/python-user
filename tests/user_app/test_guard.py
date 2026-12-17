# tests/user_app/test_guard.py
"""Architecture guards for the app package (framework-provided primitives)."""

from pathlib import Path

from rhosocial.agentplane.guard import (
    assert_action_signature,
    assert_action_specs,
    assert_no_action_methods,
    assert_no_bridges,
    assert_no_mutable_instance_state,
    assert_typed_action_io,
    assert_validation_lives_in_models,
)

from rhosocial.user_app.app import controller_specs

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = REPO_ROOT / "apps" / "user_app" / "src" / "rhosocial" / "user_app"
LIBRARY_ROOT = REPO_ROOT / "src" / "rhosocial" / "user"


def test_controller_specs_are_valid():
    specs = controller_specs()
    assert_action_specs(specs)
    assert_typed_action_io(specs)


def test_action_classes_follow_the_contract():
    classes = [type(spec.action) for spec in controller_specs()]
    assert_action_signature(*classes)
    assert_no_mutable_instance_state(*classes)


def test_app_package_stays_typed_and_bridge_free():
    assert_no_action_methods(APP_ROOT)
    assert_validation_lives_in_models(APP_ROOT)
    assert_no_bridges(APP_ROOT)


def test_library_layer_never_imports_the_app():
    for path in LIBRARY_ROOT.rglob("*.py"):
        assert "user_app" not in path.read_text(encoding="utf-8"), path


def test_every_app_scope_is_a_seeded_permission():
    """The app's scope strings and the preset policy cannot drift apart."""
    from rhosocial.user.rbac.defaults import DEFAULT_PERMISSIONS
    from rhosocial.user_app.app import ALL_SCOPES

    seeded = {permission["name"] for permission in DEFAULT_PERMISSIONS}
    assert ALL_SCOPES <= seeded, sorted(ALL_SCOPES - seeded)
