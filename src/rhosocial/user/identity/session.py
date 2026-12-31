# src/rhosocial/user/identity/session.py
"""The standalone (local) session: an HMAC-signed cookie, no server-side store.

A deployment with no identity provider (a single-user or temporary install)
signs users in with a username and a password. The browser then carries a
signed cookie holding only what the next request must be able to re-check:

``sub``           the local user id;
``issued_at``     when the cookie was issued (integer epoch seconds);
``expires_at``    when it stops being accepted (integer epoch seconds);
``session_epoch`` the ``users.session_epoch`` value it was issued under.

There is **no** in-memory session map and **no** per-process secret: the
signature uses the deployment's configured session secret, and every
verification re-reads the account row. A password change, a rotation or a
deactivation bumps ``session_epoch``, so a cookie signed before that moment
stops matching the row and is refused. That is the whole revocation mechanism.

The codec is shared with the default application's OIDC session so one HMAC
implementation covers every cookie this stack signs. Other services (cms,
llm-center, ...) import :class:`AsyncLocalSessionVerifier` and supply an
account-state source; they never trust the cookie's claims on their own.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Protocol

from ..models.identity.models import AsyncUser, User

#: Bumped when the payload shape changes; an older cookie is then ignored.
LOCAL_SESSION_VERSION = 3

#: The status a profile row must carry for a session to be accepted.
ACTIVE_STATUS = "active"

#: The status that revokes every outstanding cookie.
DISABLED_STATUS = "disabled"

#: The status reported for an account that has no profile row while the
#: source requires one.  Verifiers accept :data:`ACTIVE_STATUS` only, so this
#: refuses a profile-less account without claiming an operator disabled it.
NO_PROFILE_STATUS = "no_profile"


class SessionCodec:
    """The HMAC-SHA256 pack/unpack format shared by every surface.

    ``payload.signature`` is URL-safe base64 of the canonical JSON body
    followed by the base64 of the HMAC digest. Signature comparison is
    constant-time; a malformed, truncated or tampered token is ``None``.
    """

    @staticmethod
    def b64encode(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    @staticmethod
    def b64decode(text: str) -> bytes:
        padding = "=" * (-len(text) % 4)
        return base64.urlsafe_b64decode(text + padding)

    @staticmethod
    def sign(body: str, secret: str) -> str:
        digest = hmac.new(
            secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256
        ).digest()
        return SessionCodec.b64encode(digest)

    @classmethod
    def pack(cls, payload: Mapping[str, Any], secret: str) -> str:
        body = cls.b64encode(
            json.dumps(dict(payload), separators=(",", ":"), sort_keys=True).encode(
                "utf-8"
            )
        )
        return f"{body}.{cls.sign(body, secret)}"

    @classmethod
    def unpack(cls, token: str, secret: str) -> Optional[dict[str, Any]]:
        if not token or "." not in token:
            return None
        body, signature = token.rsplit(".", 1)
        if not hmac.compare_digest(cls.sign(body, secret), signature):
            return None
        try:
            payload = json.loads(cls.b64decode(body))
        except (ValueError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None


@dataclass(frozen=True)
class LocalSession:
    """One verified standalone session, decoded from the cookie."""

    subject: str
    issued_at: int
    expires_at: int
    session_epoch: int

    @property
    def user_id(self) -> int:
        """The local user id ``sub`` names (digits only by construction)."""
        return int(self.subject)


@dataclass(frozen=True)
class AccountState:
    """What the database says about an account right now."""

    user_id: int
    status: str = ACTIVE_STATUS
    session_epoch: int = 0


class SessionAccountSource(Protocol):
    """Reads the account row for a session check (synchronous track)."""

    def load(self, subject: str) -> Optional[AccountState]:
        ...


class AsyncSessionAccountSource(Protocol):
    """Reads the account row for a session check (asynchronous track)."""

    async def load(self, subject: str) -> Optional[AccountState]:
        ...


class LocalSessionCodec:
    """Encode and decode the standalone cookie payload.

    Decoding is pure: no database, no clock besides the one passed in. The
    verifier adds the account check.
    """

    VERSION = LOCAL_SESSION_VERSION

    @classmethod
    def encode(
        cls,
        *,
        subject: str,
        session_epoch: int,
        secret: str,
        ttl_seconds: int,
        now: Optional[float] = None,
    ) -> str:
        """Build the signed cookie value for one account."""
        issued = time.time() if now is None else now
        return SessionCodec.pack(
            {
                "v": cls.VERSION,
                "sub": str(subject),
                "issued_at": int(issued),
                "expires_at": int(issued + ttl_seconds),
                "session_epoch": int(session_epoch),
            },
            secret,
        )

    @classmethod
    def decode(
        cls,
        token: str,
        secret: str,
        *,
        now: Optional[float] = None,
    ) -> Optional[LocalSession]:
        """Verify the signature and the shape, or return ``None``."""
        if not secret:
            return None
        payload = SessionCodec.unpack(token, secret)
        if payload is None or payload.get("v") != cls.VERSION:
            return None
        subject = payload.get("sub")
        issued_at = payload.get("issued_at")
        expires_at = payload.get("expires_at")
        session_epoch = payload.get("session_epoch")
        if not isinstance(subject, str) or not subject.isdigit():
            return None
        for value in (issued_at, expires_at, session_epoch):
            if not isinstance(value, int) or isinstance(value, bool):
                return None
        if expires_at <= int(time.time() if now is None else now):
            return None
        return LocalSession(
            subject=subject,
            issued_at=issued_at,
            expires_at=expires_at,
            session_epoch=session_epoch,
        )


class EpochedAccount(Protocol):
    """The account-row shape the epoch helpers read.

    ``session_epoch`` is a declared column of the library's ``User`` /
    ``AsyncUser`` models, and of any ``user_model=`` the account sources are
    given (it is the row the epoch is bumped on), so the epoch is a field,
    never a probe with a fallback.
    """

    id: Any
    session_epoch: int


class UserAccountSource:
    """Read the account state from ``users`` and a profile model.

    The library anchor has no status column, so the status comes from the
    profile model the caller names (the shipped ``user_infos`` table).

    **Profiles are required by default.** An account with no profile row is
    reported as :data:`NO_PROFILE_STATUS`, which no verifier accepts, so
    sign-in, sessions and tokens all refuse it: an account that carries no
    status must not be assumed usable.  Pass ``require_profile=False`` only
    for a deployment that genuinely keeps no profile row (its account state
    lives elsewhere, e.g. the identity provider); that restores the older
    "absent profile is not a ban" reading.

    The constructor refuses the one combination that can never be satisfied:
    ``require_profile`` left at ``True`` while no ``status_model`` is named
    (there would be no profile row to require).  Such a deployment opts out
    explicitly, which is also what names its intent at the call site.
    """

    def __init__(self, user_model=None, status_model=None, *, require_profile=True) -> None:
        if require_profile and status_model is None:
            raise ValueError(
                "UserAccountSource requires a profile row but no status_model "
                "was named: pass status_model=<profile model>, or "
                "require_profile=False for a deployment that keeps account "
                "state without profile rows."
            )
        self._users = User if user_model is None else user_model
        self._statuses = status_model
        self._require_profile = bool(require_profile)

    def load(self, subject: str) -> Optional[AccountState]:
        try:
            user_id = int(subject)
        except (TypeError, ValueError):
            return None
        user = self._users.find_one(user_id)
        if user is None:
            return None
        return AccountState(
            user_id=user_id,
            status=self.status_of(user),
            session_epoch=int(user.session_epoch or 0),
        )

    def status_of(self, user: Any) -> str:
        if self._statuses is None:
            # Only reachable with require_profile=False: the deployment
            # declares no profile table, so there is no row to read.
            return ACTIVE_STATUS
        rows = (
            self._statuses.query()
            .where(self._statuses.c.user_id == user.id)
            .all()
        )
        if rows:
            return str(rows[0].status)
        return NO_PROFILE_STATUS if self._require_profile else ACTIVE_STATUS


class AsyncUserAccountSource:
    """Async twin of :class:`UserAccountSource`."""

    def __init__(self, user_model=None, status_model=None, *, require_profile=True) -> None:
        if require_profile and status_model is None:
            raise ValueError(
                "AsyncUserAccountSource requires a profile row but no "
                "status_model was named: pass status_model=<profile model>, "
                "or require_profile=False for a deployment that keeps account "
                "state without profile rows."
            )
        self._users = AsyncUser if user_model is None else user_model
        self._statuses = status_model
        self._require_profile = bool(require_profile)

    async def load(self, subject: str) -> Optional[AccountState]:
        try:
            user_id = int(subject)
        except (TypeError, ValueError):
            return None
        user = await self._users.find_one(user_id)
        if user is None:
            return None
        return AccountState(
            user_id=user_id,
            status=await self.status_of(user),
            session_epoch=int(user.session_epoch or 0),
        )

    async def status_of(self, user: Any) -> str:
        if self._statuses is None:
            # Only reachable with require_profile=False: the deployment
            # declares no profile table, so there is no row to read.
            return ACTIVE_STATUS
        rows = (
            await self._statuses.query()
            .where(self._statuses.c.user_id == user.id)
            .all()
        )
        if rows:
            return str(rows[0].status)
        return NO_PROFILE_STATUS if self._require_profile else ACTIVE_STATUS


class LocalSessionVerifier:
    """Verify a standalone cookie against the account row (synchronous).

    Every call re-reads the account: a signature is not a statement about the
    present. A cookie whose epoch no longer matches the row, or whose account
    is no longer active, is refused exactly like a forged one.
    """

    def __init__(self, secret: str, accounts: SessionAccountSource) -> None:
        self._secret = secret
        self._accounts = accounts

    def verify(
        self, token: str, *, now: Optional[float] = None
    ) -> Optional[LocalSession]:
        session = LocalSessionCodec.decode(token, self._secret, now=now)
        if session is None:
            return None
        state = self._accounts.load(session.subject)
        if state is None:
            return None
        if state.status != ACTIVE_STATUS:
            return None
        if state.session_epoch != session.session_epoch:
            return None
        return session


class AsyncLocalSessionVerifier:
    """Async twin of :class:`LocalSessionVerifier`."""

    def __init__(self, secret: str, accounts: AsyncSessionAccountSource) -> None:
        self._secret = secret
        self._accounts = accounts

    async def verify(
        self, token: str, *, now: Optional[float] = None
    ) -> Optional[LocalSession]:
        session = LocalSessionCodec.decode(token, self._secret, now=now)
        if session is None:
            return None
        state = await self._accounts.load(session.subject)
        if state is None:
            return None
        if state.status != ACTIVE_STATUS:
            return None
        if state.session_epoch != session.session_epoch:
            return None
        return session


class SessionEpoch:
    """The ``users.session_epoch`` value and its one mutation."""

    @classmethod
    def value(cls, user: EpochedAccount) -> int:
        return int(user.session_epoch or 0)

    @classmethod
    def bump(cls, user: EpochedAccount) -> int:
        """Move the account to the next epoch and return it.

        The row is re-read first: the caller's object may predate the write
        that issued the cookie in its hand.
        """
        row = User.find_one(user.id)
        if row is None:
            raise LookupError(f"user {user.id} not found")
        row.session_epoch = cls.value(row) + 1
        row.save()
        return row.session_epoch


class AsyncSessionEpoch:
    """Async twin of :class:`SessionEpoch`."""

    @classmethod
    def value(cls, user: EpochedAccount) -> int:
        return int(user.session_epoch or 0)

    @classmethod
    async def bump(cls, user: EpochedAccount) -> int:
        row = await AsyncUser.find_one(user.id)
        if row is None:
            raise LookupError(f"user {user.id} not found")
        row.session_epoch = cls.value(row) + 1
        await row.save()
        return row.session_epoch


__all__ = [
    "ACTIVE_STATUS",
    "AccountState",
    "AsyncLocalSessionVerifier",
    "AsyncSessionAccountSource",
    "AsyncSessionEpoch",
    "AsyncUserAccountSource",
    "DISABLED_STATUS",
    "LOCAL_SESSION_VERSION",
    "LocalSession",
    "LocalSessionCodec",
    "LocalSessionVerifier",
    "NO_PROFILE_STATUS",
    "SessionAccountSource",
    "SessionCodec",
    "SessionEpoch",
    "UserAccountSource",
]
