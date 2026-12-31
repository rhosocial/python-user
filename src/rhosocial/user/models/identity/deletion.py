# src/rhosocial/user/models/identity/deletion.py
"""User-data deletion workflow and identity tombstones -- optional module.

Adopt-by-import: importing this module registers ``deletion_requests`` and
``identity_tombstones``. The workflow is a small state machine::

    requested -> in_progress -> completed
        |               |
        +---------------+--> rejected

``request_deletion`` records the intent, ``mark_forwarded`` records that it was
handed to the systems that actually erase the data, and ``complete_deletion``
does the local erasure and closes the request. ``reject_deletion`` closes a
request that will not be carried out. Every transition is refused (``ValueError``)
when it does not belong to the machine's current state.

**Tombstones and re-registration.** A completed deletion keeps a one-way
fingerprint of every external identity it removed (``identity_tombstones``).
A later login with the same ``(provider, subject)`` is refused by
:func:`rhosocial.user.models.identity.federation.link_external_identity` instead of
silently recreating the account: "the user asked to be forgotten" must survive
the next OAuth callback. Re-registration is therefore **not** automatic. It is
allowed only after an operator explicitly calls :func:`clear_tombstone`, which
is the deliberate, auditable exception -- for a withdrawn request or a mistake
-- and never something a login flow can do on its own.

The fingerprint is a deterministic SHA-256 of ``provider`` and ``subject``: a
lookup needs the same value every time, so it cannot be salted per row. It
prevents accidental resurrection; it is not an anonymity guarantee against
someone who already knows the subject string.

**Events.** The lifecycle publishes on :mod:`rhosocial.user.events`:
``user.deletion_requested`` and ``user.deletion_completed``. Their payloads
carry the standard entity keys (``entity_type`` / ``entity_id`` /
``actor_user_id`` / ``after``), so the audit domain persists them without any
extra wiring.

The module only erases data owned by the identity domain (the user row and the
optional profile / password / federation tables that are actually registered).
RBAC rows belong to :mod:`rhosocial.user.rbac`, which depends on identity and
not the other way around; a deployment that adopted it subscribes to the
completion event instead of being reached into from here.
"""

import hashlib
from datetime import datetime, timezone
from typing import ClassVar, Dict, Optional

try:
    from typing import Annotated
except ImportError:  # Python 3.8
    from typing_extensions import Annotated

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base import UseConstraint, UseIndex, UseSqlType
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.backend.expression import (
    ColumnUniqueConstraint,
)
from rhosocial.activerecord.backend.expression.types import (
    IntegerType,
    TextType,
    TimestampType,
    VarCharType,
)
from rhosocial.activerecord.field import IntegerPKMixin, DefaultTimestampMixin

from ..._sources import SOURCES, register_source
from ...events import emit, emit_async
from .models import AsyncUser, User

#: Delete the identity row and everything the identity domain owns.
SCOPE_ALL = "all"
#: Remove and tombstone external identity links only; keep the user row.
SCOPE_EXTERNAL_IDENTITIES = "external_identities"
VALID_SCOPES = (SCOPE_ALL, SCOPE_EXTERNAL_IDENTITIES)

STATE_REQUESTED = "requested"
STATE_IN_PROGRESS = "in_progress"
STATE_COMPLETED = "completed"
STATE_REJECTED = "rejected"
VALID_STATES = (STATE_REQUESTED, STATE_IN_PROGRESS, STATE_COMPLETED, STATE_REJECTED)
#: States in which a request is still being worked on.
OPEN_STATES = (STATE_REQUESTED, STATE_IN_PROGRESS)

EVENT_DELETION_REQUESTED = "user.deletion_requested"
EVENT_DELETION_COMPLETED = "user.deletion_completed"

#: Domain separation for the tombstone fingerprint, so the digest cannot
#: collide with a bare hash of the subject computed for another purpose.
_FINGERPRINT_PREFIX = "rhosocial.user.tombstone.v1"


class TombstonedIdentityError(ValueError):
    """An external identity was deleted and must not be linked again.

    Subclasses ``ValueError`` because every other refusal of
    :func:`~rhosocial.user.models.identity.federation.link_external_identity` is one;
    callers that only know the old contract keep working, and callers that care
    can distinguish "already linked" from "deliberately forgotten".
    """


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- models ------------------------------------------------------------------


@register_source("identity")
class DeletionRequest(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """One request to delete a user's data, with its lifecycle state."""

    @classmethod
    def table_name(cls):
        return "deletion_requests"

    user_id: Annotated[
        int,
        UseSqlType(IntegerType()),
        UseIndex(
            name="idx_deletion_requests_user",
            columns=["user_id", "state"],
            if_not_exists=True,
        ),
    ]
    requested_by: Annotated[Optional[int], UseSqlType(IntegerType())] = None
    scope: Annotated[str, UseSqlType(VarCharType(length=32))] = SCOPE_ALL
    reason: Annotated[Optional[str], UseSqlType(TextType())] = None
    state: Annotated[str, UseSqlType(VarCharType(length=16))] = STATE_REQUESTED
    completed_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncDeletionRequest(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`DeletionRequest`."""

    @classmethod
    def table_name(cls):
        return "deletion_requests"

    user_id: Annotated[
        int,
        UseSqlType(IntegerType()),
        UseIndex(
            name="idx_deletion_requests_user",
            columns=["user_id", "state"],
            if_not_exists=True,
        ),
    ]
    requested_by: Annotated[Optional[int], UseSqlType(IntegerType())] = None
    scope: Annotated[str, UseSqlType(VarCharType(length=32))] = SCOPE_ALL
    reason: Annotated[Optional[str], UseSqlType(TextType())] = None
    state: Annotated[str, UseSqlType(VarCharType(length=16))] = STATE_REQUESTED
    completed_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()


@register_source("identity")
class IdentityTombstone(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """A one-way fingerprint of an external identity that must stay deleted."""

    @classmethod
    def table_name(cls):
        return "identity_tombstones"

    identity_hash: Annotated[
        str,
        UseSqlType(VarCharType(length=64)),
        UseConstraint(ColumnUniqueConstraint),
    ]

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncIdentityTombstone(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`IdentityTombstone`."""

    @classmethod
    def table_name(cls):
        return "identity_tombstones"

    identity_hash: Annotated[
        str,
        UseSqlType(VarCharType(length=64)),
        UseConstraint(ColumnUniqueConstraint),
    ]

    c: ClassVar[FieldProxy] = FieldProxy()


# --- tombstones --------------------------------------------------------------


def identity_fingerprint(provider: str, subject: str) -> str:
    """Return the stable one-way fingerprint stored in a tombstone."""
    material = f"{_FINGERPRINT_PREFIX}\0{provider}\0{subject}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def tombstone_identity(provider: str, subject: str) -> IdentityTombstone:
    """Record that ``(provider, subject)`` was deleted; idempotent."""
    fingerprint = identity_fingerprint(provider, subject)
    row, _created = IdentityTombstone.find_one_or_create(identity_hash=fingerprint)
    return row


async def tombstone_identity_async(
    provider: str, subject: str
) -> AsyncIdentityTombstone:
    """Async twin of :func:`tombstone_identity`."""
    fingerprint = identity_fingerprint(provider, subject)
    row, _created = await AsyncIdentityTombstone.find_one_or_create(
        identity_hash=fingerprint
    )
    return row


def is_tombstoned(provider: str, subject: str) -> bool:
    """Whether this external identity was deleted and must not be relinked."""
    fingerprint = identity_fingerprint(provider, subject)
    rows = (
        IdentityTombstone.query()
        .where(IdentityTombstone.c.identity_hash == fingerprint)
        .all()
    )
    return bool(rows)


async def is_tombstoned_async(provider: str, subject: str) -> bool:
    """Async twin of :func:`is_tombstoned`."""
    fingerprint = identity_fingerprint(provider, subject)
    rows = await (
        AsyncIdentityTombstone.query()
        .where(AsyncIdentityTombstone.c.identity_hash == fingerprint)
        .all()
    )
    return bool(rows)


def raise_if_tombstoned(provider: str, subject: str) -> None:
    """Refuse a link to a deleted external identity.

    Raises:
        TombstonedIdentityError: The identity was deleted and not cleared.
    """
    if is_tombstoned(provider, subject):
        raise TombstonedIdentityError(
            f"external identity {provider}/{subject} belongs to a deleted "
            "user; an operator must clear the tombstone before it can be "
            "linked again"
        )


async def raise_if_tombstoned_async(provider: str, subject: str) -> None:
    """Async twin of :func:`raise_if_tombstoned`."""
    if await is_tombstoned_async(provider, subject):
        raise TombstonedIdentityError(
            f"external identity {provider}/{subject} belongs to a deleted "
            "user; an operator must clear the tombstone before it can be "
            "linked again"
        )


def clear_tombstone(provider: str, subject: str) -> int:
    """Remove the tombstone of ``(provider, subject)``; returns rows removed.

    This is the **only** way back to re-registration, and it is deliberately
    explicit: a login flow never calls it. Use it for a withdrawn request or
    after confirming the person really wants a new account.
    """
    fingerprint = identity_fingerprint(provider, subject)
    rows = (
        IdentityTombstone.query()
        .where(IdentityTombstone.c.identity_hash == fingerprint)
        .all()
    )
    for row in rows:
        row.delete()
    return len(rows)


async def clear_tombstone_async(provider: str, subject: str) -> int:
    """Async twin of :func:`clear_tombstone`."""
    fingerprint = identity_fingerprint(provider, subject)
    rows = await (
        AsyncIdentityTombstone.query()
        .where(AsyncIdentityTombstone.c.identity_hash == fingerprint)
        .all()
    )
    for row in rows:
        await row.delete()
    return len(rows)


# --- request lifecycle -------------------------------------------------------


def _require_user(user_id: int):
    user = User.find_one(user_id)
    if user is None:
        raise ValueError(f"user {user_id} does not exist")
    return user


async def _require_user_async(user_id: int):
    user = await AsyncUser.find_one(user_id)
    if user is None:
        raise ValueError(f"user {user_id} does not exist")
    return user


def _open_request(user_id: int) -> Optional[DeletionRequest]:
    rows = (
        DeletionRequest.query()
        .where(DeletionRequest.c.user_id == user_id)
        .where(DeletionRequest.c.state.in_(list(OPEN_STATES)))
        .order_by((DeletionRequest.c.id, "ASC"))
        .all()
    )
    return rows[0] if rows else None


async def _open_request_async(user_id: int) -> Optional[AsyncDeletionRequest]:
    rows = await (
        AsyncDeletionRequest.query()
        .where(AsyncDeletionRequest.c.user_id == user_id)
        .where(AsyncDeletionRequest.c.state.in_(list(OPEN_STATES)))
        .order_by((AsyncDeletionRequest.c.id, "ASC"))
        .all()
    )
    return rows[0] if rows else None


def request_deletion(
    user_id: int,
    *,
    requested_by: Optional[int] = None,
    scope: str = SCOPE_ALL,
    reason: Optional[str] = None,
) -> DeletionRequest:
    """Open a deletion request for *user_id* and publish its event.

    Idempotent while a request is open: the existing ``requested`` /
    ``in_progress`` row is returned instead of stacking a second one (the
    one-open-request-per-user rule is service-enforced; a partial unique index
    would not be portable across the supported backends).
    """
    if scope not in VALID_SCOPES:
        raise ValueError(f"unknown deletion scope: {scope!r}")
    _require_user(user_id)
    existing = _open_request(user_id)
    if existing is not None:
        return existing
    request = DeletionRequest(
        user_id=user_id,
        requested_by=requested_by,
        scope=scope,
        reason=reason,
        state=STATE_REQUESTED,
    )
    request.save()
    emit(
        EVENT_DELETION_REQUESTED,
        entity_type="user",
        entity_id=user_id,
        actor_user_id=requested_by,
        after={"request_id": request.id, "scope": scope, "state": STATE_REQUESTED},
    )
    return request


async def request_deletion_async(
    user_id: int,
    *,
    requested_by: Optional[int] = None,
    scope: str = SCOPE_ALL,
    reason: Optional[str] = None,
) -> AsyncDeletionRequest:
    """Async twin of :func:`request_deletion`."""
    if scope not in VALID_SCOPES:
        raise ValueError(f"unknown deletion scope: {scope!r}")
    await _require_user_async(user_id)
    existing = await _open_request_async(user_id)
    if existing is not None:
        return existing
    request = AsyncDeletionRequest(
        user_id=user_id,
        requested_by=requested_by,
        scope=scope,
        reason=reason,
        state=STATE_REQUESTED,
    )
    await request.save()
    await emit_async(
        EVENT_DELETION_REQUESTED,
        entity_type="user",
        entity_id=user_id,
        actor_user_id=requested_by,
        after={"request_id": request.id, "scope": scope, "state": STATE_REQUESTED},
    )
    return request


def mark_forwarded(request: DeletionRequest) -> DeletionRequest:
    """Move a request to ``in_progress`` (handed to the erasing systems)."""
    if request.state == STATE_IN_PROGRESS:
        return request
    if request.state != STATE_REQUESTED:
        raise ValueError(
            f"cannot forward a deletion request in state {request.state!r}"
        )
    request.state = STATE_IN_PROGRESS
    request.save()
    return request


async def mark_forwarded_async(
    request: AsyncDeletionRequest,
) -> AsyncDeletionRequest:
    """Async twin of :func:`mark_forwarded`."""
    if request.state == STATE_IN_PROGRESS:
        return request
    if request.state != STATE_REQUESTED:
        raise ValueError(
            f"cannot forward a deletion request in state {request.state!r}"
        )
    request.state = STATE_IN_PROGRESS
    await request.save()
    return request


def reject_deletion(
    request: DeletionRequest, *, reason: Optional[str] = None
) -> DeletionRequest:
    """Close an open request as ``rejected`` (data is kept)."""
    if request.state not in OPEN_STATES:
        raise ValueError(f"cannot reject a deletion request in state {request.state!r}")
    request.state = STATE_REJECTED
    if reason is not None:
        request.reason = reason
    request.save()
    return request


async def reject_deletion_async(
    request: AsyncDeletionRequest,
    *,
    reason: Optional[str] = None,
) -> AsyncDeletionRequest:
    """Async twin of :func:`reject_deletion`."""
    if request.state not in OPEN_STATES:
        raise ValueError(f"cannot reject a deletion request in state {request.state!r}")
    request.state = STATE_REJECTED
    if reason is not None:
        request.reason = reason
    await request.save()
    return request


def _purge_external_identities(user) -> int:
    """Tombstone and delete the user's external identity links."""
    if "external_identities" not in SOURCES:
        return 0
    from .federation import ExternalIdentity

    rows = ExternalIdentity.query().where(ExternalIdentity.c.user_id == user.id).all()
    for row in rows:
        tombstone_identity(row.provider, row.subject)
        row.delete()
    return len(rows)


async def _purge_external_identities_async(user) -> int:
    if "external_identities" not in SOURCES:
        return 0
    from .federation import AsyncExternalIdentity

    rows = await (
        AsyncExternalIdentity.query()
        .where(AsyncExternalIdentity.c.user_id == user.id)
        .all()
    )
    for row in rows:
        await tombstone_identity_async(row.provider, row.subject)
        await row.delete()
    return len(rows)


#: Application-registered cleaners for tables that live outside the identity
#: domain. The core does not know a profile or preference model.
_SYNC_PURGE_HOOKS = []
_ASYNC_PURGE_HOOKS = []


def register_purge_hooks(sync_hook=None, async_hook=None) -> None:
    """Register callables removing a user's application-owned rows."""
    if sync_hook is not None and sync_hook not in _SYNC_PURGE_HOOKS:
        _SYNC_PURGE_HOOKS.append(sync_hook)
    if async_hook is not None and async_hook not in _ASYNC_PURGE_HOOKS:
        _ASYNC_PURGE_HOOKS.append(async_hook)


def _purge_credentials_and_profile(user) -> Dict[str, int]:
    """Delete the optional password and application-owned rows of the user."""
    counts = {"password_auths": 0, "profiles": 0}
    if "password_auths" in SOURCES:
        from .password import PasswordAuth

        counts["password_auths"] = (
            PasswordAuth.query().where(PasswordAuth.c.user_id == user.id).delete_all()
        )
    for hook in _SYNC_PURGE_HOOKS:
        counts["profiles"] += hook(user)
    return counts


async def _purge_credentials_and_profile_async(user) -> Dict[str, int]:
    counts = {"password_auths": 0, "profiles": 0}
    if "password_auths" in SOURCES:
        from .password import AsyncPasswordAuth

        counts["password_auths"] = (
            await AsyncPasswordAuth.query()
            .where(AsyncPasswordAuth.c.user_id == user.id)
            .delete_all()
        )
    for hook in _ASYNC_PURGE_HOOKS:
        counts["profiles"] += await hook(user)
    return counts


def _surviving_actor(actor_user_id: Optional[int]) -> Optional[int]:
    """The actor id, but only while that user row still exists.

    ``audit_log.actor_user_id`` references ``users(id)``, and a completion
    event that follows the erasure of its own actor cannot name it: the row
    would break the foreign key. The erasure is the point of the request, so
    the completion row records the action and leaves the actor empty.
    """
    if actor_user_id is None:
        return None
    return actor_user_id if User.find_one(actor_user_id) is not None else None


async def _surviving_actor_async(actor_user_id: Optional[int]) -> Optional[int]:
    """Async twin of :func:`_surviving_actor`."""
    if actor_user_id is None:
        return None
    return (
        actor_user_id if await AsyncUser.find_one(actor_user_id) is not None else None
    )


def complete_deletion(
    request: DeletionRequest, actor_user_id: Optional[int] = None
) -> Dict[str, int]:
    """Erase the requested data, close the request and publish completion.

    ``scope`` decides how far the erasure goes: ``all`` removes the user row
    and everything the identity domain owns; ``external_identities`` only
    removes (and tombstones) the external links. Returns per-table counts.
    """
    if request.state not in OPEN_STATES:
        raise ValueError(
            f"cannot complete a deletion request in state {request.state!r}"
        )
    user = _require_user(request.user_id)
    backend = User.backend()
    counts: Dict[str, int] = {}
    with backend.transaction():
        counts["external_identities"] = _purge_external_identities(user)
        if request.scope == SCOPE_ALL:
            counts.update(_purge_credentials_and_profile(user))
            user.delete()
            counts["users"] = 1
        request.state = STATE_COMPLETED
        request.completed_at = _now()
        request.save()
    emit(
        EVENT_DELETION_COMPLETED,
        entity_type="user",
        entity_id=request.user_id,
        actor_user_id=_surviving_actor(actor_user_id),
        after={
            "request_id": request.id,
            "scope": request.scope,
            "state": STATE_COMPLETED,
        },
    )
    return counts


async def complete_deletion_async(
    request: AsyncDeletionRequest,
    actor_user_id: Optional[int] = None,
) -> Dict[str, int]:
    """Async twin of :func:`complete_deletion`."""
    if request.state not in OPEN_STATES:
        raise ValueError(
            f"cannot complete a deletion request in state {request.state!r}"
        )
    user = await _require_user_async(request.user_id)
    backend = AsyncUser.backend()
    counts: Dict[str, int] = {}
    async with backend.transaction():
        counts["external_identities"] = await _purge_external_identities_async(user)
        if request.scope == SCOPE_ALL:
            counts.update(await _purge_credentials_and_profile_async(user))
            await user.delete()
            counts["users"] = 1
        request.state = STATE_COMPLETED
        request.completed_at = _now()
        await request.save()
    await emit_async(
        EVENT_DELETION_COMPLETED,
        entity_type="user",
        entity_id=request.user_id,
        actor_user_id=await _surviving_actor_async(actor_user_id),
        after={
            "request_id": request.id,
            "scope": request.scope,
            "state": STATE_COMPLETED,
        },
    )
    return counts


__all__ = [
    "SCOPE_ALL",
    "SCOPE_EXTERNAL_IDENTITIES",
    "VALID_SCOPES",
    "STATE_REQUESTED",
    "STATE_IN_PROGRESS",
    "STATE_COMPLETED",
    "STATE_REJECTED",
    "VALID_STATES",
    "OPEN_STATES",
    "EVENT_DELETION_REQUESTED",
    "EVENT_DELETION_COMPLETED",
    "TombstonedIdentityError",
    "DeletionRequest",
    "AsyncDeletionRequest",
    "IdentityTombstone",
    "AsyncIdentityTombstone",
    "identity_fingerprint",
    "tombstone_identity",
    "tombstone_identity_async",
    "is_tombstoned",
    "is_tombstoned_async",
    "raise_if_tombstoned",
    "raise_if_tombstoned_async",
    "clear_tombstone",
    "clear_tombstone_async",
    "request_deletion",
    "request_deletion_async",
    "register_purge_hooks",
    "mark_forwarded",
    "mark_forwarded_async",
    "reject_deletion",
    "reject_deletion_async",
    "complete_deletion",
    "complete_deletion_async",
]
