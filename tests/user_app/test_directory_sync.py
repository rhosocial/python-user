# tests/user_app/test_directory_sync.py
"""Status propagation to the tracker's local directory."""

from __future__ import annotations

from types import SimpleNamespace

from rhosocial.user_app import directory_sync as sync


class _Response:
    status_code = 200


class _Client:
    calls: list[tuple] = []

    def __init__(self, *args, **kwargs) -> None:
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args) -> None:
        return None

    async def post(self, url, *, json, headers):
        self.__class__.calls.append((url, json, headers))
        return _Response()


def test_config_requires_both_url_and_token() -> None:
    settings = SimpleNamespace(
        tracker_sync_url="http://tracker/internal/users/status",
        tracker_sync_token="",
        tracker_sync_timeout=5.0,
    )
    assert sync.TrackerSyncConfig.from_settings(settings) is None

    settings.tracker_sync_token = "secret"
    config = sync.TrackerSyncConfig.from_settings(settings)
    assert config is not None and config.token == "secret"


async def test_sync_posts_the_identity_and_disabled_flag(monkeypatch) -> None:
    async def subject(user_id: int):
        assert user_id == 1
        return "alice-sub"

    monkeypatch.setattr(sync, "_subject_async", subject)
    monkeypatch.setattr(sync.httpx, "AsyncClient", _Client)
    monkeypatch.setenv("USER_OIDC_ISSUER", "https://issuer.example/realms/main")
    sync.configure_tracker_sync(
        sync.TrackerSyncConfig(
            url="http://tracker/internal/users/status",
            token="sync-secret",
        )
    )

    assert await sync.sync_status_async(1, True, reason="offboarding")

    url, body, headers = _Client.calls[-1]
    assert url == "http://tracker/internal/users/status"
    assert body == {
        "issuer": "https://issuer.example/realms/main",
        "subject": "alice-sub",
        "disabled": True,
        "reason": "offboarding",
    }
    assert headers == {"X-Directory-Token": "sync-secret"}


async def test_sync_is_a_noop_without_configuration(monkeypatch) -> None:
    monkeypatch.delenv("USER_TRACKER_SYNC_URL", raising=False)
    monkeypatch.delenv("USER_TRACKER_SYNC_TOKEN", raising=False)
    sync.configure_tracker_sync(None)

    assert await sync.sync_status_async(1, True) is False
