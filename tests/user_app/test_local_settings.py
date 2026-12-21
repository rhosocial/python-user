# tests/user_app/test_local_settings.py
"""The identity system is a deployment decision, not a request parameter."""

from __future__ import annotations

import pytest

from rhosocial.user.app.local.serve import settings_from_environment
from rhosocial.user.app.local.settings import Settings
from rhosocial.user.app.local.web import create_web_app


def test_settings_reject_another_identity_system():
    with pytest.raises(ValueError, match="identity_system='local'"):
        Settings(identity_system="agentplane")


def test_the_environment_defaults_to_local(monkeypatch):
    monkeypatch.delenv("USER_IDENTITY_SYSTEM", raising=False)
    settings = settings_from_environment()
    assert settings.identity_system == "local"


def test_an_unregistered_identity_system_is_rejected(monkeypatch):
    monkeypatch.setenv("USER_IDENTITY_SYSTEM", "keycloak")
    with pytest.raises(RuntimeError, match="not a registered identity system"):
        settings_from_environment()


def test_the_local_app_refuses_the_agentplane_identity_system(monkeypatch):
    monkeypatch.setenv("USER_IDENTITY_SYSTEM", "agentplane")
    with pytest.raises(RuntimeError, match="cannot run identity system"):
        settings_from_environment()


def test_no_route_or_parameter_switches_the_identity_system():
    app = create_web_app(
        Settings(connection=None, session_secure=False), configure_models=False
    )
    for route in app.routes:
        path = getattr(route, "path", "")
        assert "identity_system" not in path
        dependant = getattr(route, "dependant", None)
        if dependant is not None:
            names = {param.name for param in dependant.query_params}
            names |= {param.name for param in dependant.body_params}
            assert "identity_system" not in names


def test_settings_repr_hides_secrets():
    settings = Settings(
        connection=None,
        bearer_token="operator-secret",
        session_secret="session-signing-secret",
    )

    text = repr(settings)

    assert "operator-secret" not in text
    assert "session-signing-secret" not in text
