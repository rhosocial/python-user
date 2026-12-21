# src/rhosocial/user/app/agentplane/directory_sync.py
"""Best-effort propagation of account status to the tracker's local directory.

Keycloak is authoritative; the tracker keeps ``ghat_users.disabled_at`` as a
fast local deny cache. When the tracker sync URL and token are configured, a
status change is posted to it after the Keycloak and local updates. Failure is
logged but does not roll back the authoritative change: the tracker can be
synced again and the access token still expires.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx

from rhosocial.user.identity.federation import (
    PROVIDER_KEYCLOAK,
    AsyncExternalIdentity,
    ExternalIdentity,
)

logger = logging.getLogger(__name__)


class TrackerSyncError(RuntimeError):
    """The tracker directory could not be updated."""


@dataclass(frozen=True)
class TrackerSyncConfig:
    url: str
    token: str
    timeout: float = 5.0

    @classmethod
    def from_environment(cls) -> Optional["TrackerSyncConfig"]:
        url = os.environ.get("USER_TRACKER_SYNC_URL", "").strip()
        token = os.environ.get("USER_TRACKER_SYNC_TOKEN", "").strip()
        if not url or not token:
            return None
        return cls(
            url=url,
            token=token,
            timeout=float(os.environ.get("USER_TRACKER_SYNC_TIMEOUT", "5")),
        )

    @classmethod
    def from_settings(cls, settings: Any) -> Optional["TrackerSyncConfig"]:
        url = str(getattr(settings, "tracker_sync_url", "") or "").strip()
        token = str(getattr(settings, "tracker_sync_token", "") or "").strip()
        if not url or not token:
            return None
        return cls(
            url=url,
            token=token,
            timeout=float(getattr(settings, "tracker_sync_timeout", 5.0)),
        )


_TRACKER: Optional[TrackerSyncConfig] = None


def configure_tracker_sync(config: Optional[TrackerSyncConfig]) -> None:
    global _TRACKER
    _TRACKER = config


def _effective_config() -> Optional[TrackerSyncConfig]:
    return _TRACKER or TrackerSyncConfig.from_environment()


async def _subject_async(user_id: int) -> Optional[str]:
    rows = await (
        AsyncExternalIdentity.query()
        .where(AsyncExternalIdentity.c.user_id == user_id)
        .where(AsyncExternalIdentity.c.provider == PROVIDER_KEYCLOAK)
        .all()
    )
    return rows[0].subject if rows else None


def _subject_sync(user_id: int) -> Optional[str]:
    rows = (
        ExternalIdentity.query()
        .where(ExternalIdentity.c.user_id == user_id)
        .where(ExternalIdentity.c.provider == PROVIDER_KEYCLOAK)
        .all()
    )
    return rows[0].subject if rows else None


async def _deliver_async(
    config: TrackerSyncConfig, issuer: str, subject: str, disabled: bool, reason: str
) -> None:
    try:
        async with httpx.AsyncClient(timeout=config.timeout) as client:
            response = await client.post(
                config.url,
                json={
                    "issuer": issuer,
                    "subject": subject,
                    "disabled": disabled,
                    "reason": reason,
                },
                headers={"X-Directory-Token": config.token},
            )
    except httpx.HTTPError as exc:
        raise TrackerSyncError(f"tracker directory sync failed: {exc}") from exc
    if response.status_code >= 400:
        raise TrackerSyncError(
            f"tracker directory sync failed: HTTP {response.status_code}"
        )


def _deliver_sync(
    config: TrackerSyncConfig, issuer: str, subject: str, disabled: bool, reason: str
) -> None:
    try:
        with httpx.Client(timeout=config.timeout) as client:
            response = client.post(
                config.url,
                json={
                    "issuer": issuer,
                    "subject": subject,
                    "disabled": disabled,
                    "reason": reason,
                },
                headers={"X-Directory-Token": config.token},
            )
    except httpx.HTTPError as exc:
        raise TrackerSyncError(f"tracker directory sync failed: {exc}") from exc
    if response.status_code >= 400:
        raise TrackerSyncError(
            f"tracker directory sync failed: HTTP {response.status_code}"
        )


async def _enqueue_async(
    *,
    user_id: int,
    issuer: str,
    subject: str,
    disabled: bool,
    reason: str,
    error: str,
) -> None:
    from rhosocial.user.app.local.sync_outbox import enqueue_async

    await enqueue_async(
        user_id=user_id,
        issuer=issuer,
        subject=subject,
        disabled=disabled,
        reason=reason or None,
        error=error,
    )


async def sync_status_async(user_id: int, disabled: bool, reason: str = "") -> bool:
    """Tell the tracker about a status change; ``False`` when not configured."""
    config = _effective_config()
    issuer = os.environ.get("USER_OIDC_ISSUER", "").strip()
    if config is None or not issuer:
        return False
    subject = await _subject_async(user_id)
    if subject is None:
        return False
    try:
        await _deliver_async(config, issuer, subject, disabled, reason)
    except TrackerSyncError as exc:
        try:
            await _enqueue_async(
                user_id=user_id,
                issuer=issuer,
                subject=subject,
                disabled=disabled,
                reason=reason,
                error=str(exc),
            )
        except Exception:  # noqa: BLE001 - the original failure is the answer
            logger.exception("could not enqueue the tracker sync")
        raise
    return True


def sync_status_sync(user_id: int, disabled: bool, reason: str = "") -> bool:
    """Synchronous counterpart used by the CLI."""
    config = _effective_config()
    issuer = os.environ.get("USER_OIDC_ISSUER", "").strip()
    if config is None or not issuer:
        return False
    subject = _subject_sync(user_id)
    if subject is None:
        return False
    try:
        _deliver_sync(config, issuer, subject, disabled, reason)
    except TrackerSyncError as exc:
        try:
            from rhosocial.user.app.local.sync_outbox import enqueue

            enqueue(
                user_id=user_id,
                issuer=issuer,
                subject=subject,
                disabled=disabled,
                reason=reason or None,
                error=str(exc),
            )
        except Exception:  # noqa: BLE001 - the original failure is the answer
            logger.exception("could not enqueue the tracker sync")
        raise
    return True


def _aware(value):
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def flush_pending_sync(limit: int = 20) -> int:
    """Retry due outbox rows; returns the number successfully delivered."""
    from rhosocial.user.app.local.sync_outbox import SyncEvent

    config = _effective_config()
    if config is None:
        return 0
    now = datetime.now(timezone.utc)
    rows = [
        row
        for row in SyncEvent.query().is_null(SyncEvent.c.sent_at).all()
        if _aware(row.next_attempt_at) <= now
    ][:limit]
    delivered = 0
    for row in rows:
        try:
            _deliver_sync(
                config, row.issuer, row.subject, row.disabled, row.reason or ""
            )
        except TrackerSyncError as exc:
            row.attempts += 1
            row.last_error = str(exc)
            row.next_attempt_at = now + timedelta(
                seconds=min(3600, 30 * (2 ** min(row.attempts, 7)))
            )
            row.save()
        else:
            row.sent_at = now
            row.last_error = None
            row.save()
            delivered += 1
    return delivered


async def flush_pending_async(limit: int = 20) -> int:
    """Asynchronous counterpart of :func:`flush_pending_sync`."""
    from rhosocial.user.app.local.sync_outbox import AsyncSyncEvent

    config = _effective_config()
    if config is None:
        return 0
    now = datetime.now(timezone.utc)
    rows = [
        row
        for row in await AsyncSyncEvent.query().is_null(AsyncSyncEvent.c.sent_at).all()
        if _aware(row.next_attempt_at) <= now
    ][:limit]
    delivered = 0
    for row in rows:
        try:
            await _deliver_async(
                config, row.issuer, row.subject, row.disabled, row.reason or ""
            )
        except TrackerSyncError as exc:
            row.attempts += 1
            row.last_error = str(exc)
            row.next_attempt_at = now + timedelta(
                seconds=min(3600, 30 * (2 ** min(row.attempts, 7)))
            )
            await row.save()
        else:
            row.sent_at = now
            row.last_error = None
            await row.save()
            delivered += 1
    return delivered


__all__ = [
    "TrackerSyncConfig",
    "TrackerSyncError",
    "configure_tracker_sync",
    "sync_status_async",
    "sync_status_sync",
    "flush_pending_async",
    "flush_pending_sync",
]
