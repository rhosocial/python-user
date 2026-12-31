# src/rhosocial/user/models/identity/token.py
"""Opaque local API tokens — the credential MCP/REST surfaces verify.

A standalone deployment has no authorization server, but its MCP and REST
surfaces still need a credential that identifies a *local user* and says what
that caller may do.  This module is that credential: a random opaque string the
operator hands out once, whose SHA-256 digest is the only thing stored.

What the row keeps, and why:

``user_id``
    The subject.  It is the local ``users.id``, so every row-level rule the
    application already has (ownership, tenant, profile status) applies
    unchanged.
``token_hash``
    SHA-256 of the raw token, ``UNIQUE``.  The raw value never reaches the
    database, a log line or a backup; a read-only leak therefore does not hand
    out working credentials.
``scopes``
    A space-separated scope list (the RFC 6749 shape), so a caller can be
    limited to what its surface needs.  Scopes are *data*: a scope policy
    (agentplane's ``ScopePolicy``, or the application's own) decides what they
    mean.
``expires_at`` / ``revoked_at``
    Two independent ends.  Expiry is planned at issue time; revocation is the
    operator's decision afterwards.  Both are checked on every verification,
    and deactivating the account refuses the token immediately as well.

The table is an ordinary registered DDL source (:data:`SOURCES`, domain
``identity``), so ``rhosocial.user.models.impl.postgres.migration.IdentityTables`` — the same
group an application already applies — creates it.  There is no second
definition and no runtime ``CREATE TABLE``.

Verification is a *database* answer, not a signature: :class:`LocalTokenVerifier`
and :class:`AsyncLocalTokenVerifier` look the digest up and re-read the account
row, exactly as the signed-session verifier does.  The returned principal
carries the attribute set of the framework's ``Principal`` (and its
``has_scope`` / ``central_user_id``), so a surface can wire this verifier where
it expected a ``CredentialSource`` without this library importing the framework.

The row class is injectable (``token_model=`` on both issuers and both
verifiers), so a deployment whose token table is its own model is verified by
the same logic rather than by a copy.  The shipped :class:`LocalToken` /
:class:`AsyncLocalToken` are the defaults, and passing neither changes nothing.
A substitute must provide the surface the token module relies on —
``id``, ``user_id``, ``token_hash``, ``scopes``, ``expires_at``,
``revoked_at``, and a ``c`` field proxy whose ``token_hash`` selects the row —
plus the ORM's ``save`` / ``find_one`` / ``query().where(…).all()`` on its
own rail.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, ClassVar, Iterable, List, Mapping, Optional

try:
    from typing import Annotated
except ImportError:  # Python 3.8
    from typing_extensions import Annotated

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base import UseConstraint, UseIndex, UseSqlType
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.backend.expression import ColumnUniqueConstraint
from rhosocial.activerecord.backend.expression.types import (
    IntegerType,
    TimestampType,
    VarCharType,
)
from rhosocial.activerecord.field import IntegerPKMixin, DefaultTimestampMixin

from ..._sources import register_source
from ...identity.session import (
    ACTIVE_STATUS,
    AsyncSessionAccountSource,
    SessionAccountSource,
)

#: The table this module registers.
TABLE_NAME = "local_tokens"

#: Entropy of a minted token (32 bytes -> 43 url-safe characters).
TOKEN_BYTES = 32

#: Length of the hex SHA-256 digest stored in ``token_hash``.
HASH_LENGTH = 64

#: Bound of the ``scopes`` column.  Scopes are short names; 512 characters is
#: several dozen of them, and the column stays indexable on every backend.
SCOPES_LENGTH = 512

#: ``client_id`` of a credential the service minted itself; the same value the
#: framework's ``Principal`` uses, so the two read alike in a log line.
SELF_ISSUED = "self"

#: The issuer name of a self-issued token.  It is deliberately not a URL: there
#: is no authorization server here to point a client at.
LOCAL_ISSUER = "local"


class LocalScopes:
    """The wire form of a scope list: space-separated names.

    One implementation for storage, the CLI and the verifier, so a scope string
    cannot round-trip differently through each of them.
    """

    @classmethod
    def join(cls, scopes: Iterable[str]) -> str:
        """Normalise *scopes* into the stored form (deduplicated, ordered)."""
        names = sorted({str(scope).strip() for scope in scopes if str(scope).strip()})
        return " ".join(names)

    @classmethod
    def split(cls, value: Optional[str]) -> frozenset:
        """The scope set carried by a stored value."""
        return frozenset(str(value or "").split())

    @classmethod
    def from_csv(cls, value: str) -> tuple:
        """``"a,b"`` -> ``("a", "b")``; spaces and repeats are tolerated."""
        return tuple(
            scope for scope in (part.strip() for part in value.replace(",", " ").split()) if scope
        )


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: Optional[datetime]) -> Optional[datetime]:
    """Read a stored timestamp as UTC (SQLite hands back a naive value)."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


# --- models -----------------------------------------------------------------


@register_source("identity")
class LocalToken(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """One issued opaque token: its owner, digest, scopes and two ends."""

    @classmethod
    def table_name(cls):
        return TABLE_NAME

    user_id: Annotated[
        int,
        UseSqlType(IntegerType()),
        UseIndex(name="idx_local_tokens_user", columns=["user_id"], if_not_exists=True),
    ]
    token_hash: Annotated[
        str,
        UseSqlType(VarCharType(length=HASH_LENGTH)),
        UseConstraint(
            ColumnUniqueConstraint,
            columns=["token_hash"],
            name="uq_local_token_hash",
        ),
    ]
    scopes: Annotated[str, UseSqlType(VarCharType(length=SCOPES_LENGTH))] = ""
    expires_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None
    revoked_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None

    #: A token is worthless without its account.
    __foreign_keys__ = {
        "user_id": ("users", "id", "cascade"),
    }

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncLocalToken(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`LocalToken`."""

    @classmethod
    def table_name(cls):
        return TABLE_NAME

    user_id: Annotated[
        int,
        UseSqlType(IntegerType()),
        UseIndex(name="idx_local_tokens_user", columns=["user_id"], if_not_exists=True),
    ]
    token_hash: Annotated[
        str,
        UseSqlType(VarCharType(length=HASH_LENGTH)),
        UseConstraint(
            ColumnUniqueConstraint,
            columns=["token_hash"],
            name="uq_local_token_hash",
        ),
    ]
    scopes: Annotated[str, UseSqlType(VarCharType(length=SCOPES_LENGTH))] = ""
    expires_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None
    revoked_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()


# --- what a mint/verify returns ---------------------------------------------


@dataclass(frozen=True)
class IssuedLocalToken:
    """The one moment the raw token exists on this side of the database.

    ``token`` is what the operator copies; it is not recoverable afterwards.
    """

    token: str
    token_id: int
    user_id: int
    scopes: frozenset
    expires_at: Optional[datetime]

    def describe(self) -> str:
        """A one-line, non-secret summary for the CLI."""
        ends = "never" if self.expires_at is None else self.expires_at.isoformat()
        names = " ".join(sorted(self.scopes)) or "(none)"
        return f"id={self.token_id} user={self.user_id} scopes={names} expires_at={ends}"


@dataclass(frozen=True)
class LocalTokenPrincipal:
    """A verified token, in the attribute shape a ``CredentialSource`` yields.

    The field names are the framework's ``Principal`` names on purpose: a
    surface that resolves its caller through either object reads the same
    attributes.  This library does not import the framework (its core stays
    dependency-free), so the value object carries the handful of members the
    surfaces actually use: ``subject``, ``scopes``, ``has_scope`` and
    ``central_user_id``.
    """

    subject: str
    scopes: frozenset
    expires_at: Optional[int]
    token_id: Optional[str]
    claims: Mapping[str, Any] = field(default_factory=dict)
    rate: Any = None
    client_id: str = SELF_ISSUED
    issuer: str = LOCAL_ISSUER
    resource: str = ""

    @property
    def central_user_id(self) -> str:
        """The ``sub`` under the resource server's vocabulary."""
        return self.subject

    def has_scope(self, scope: str) -> bool:
        return scope in self.scopes

    def __str__(self) -> str:  # pragma: no cover - display only
        return f"{self.subject} via {self.client_id}"


@dataclass(frozen=True)
class LocalAccessToken:
    """The projection the MCP SDK's ``TokenVerifier`` expects.

    ``mcp.server.auth.provider.AccessToken`` is a pydantic model with exactly
    these attributes, and the SDK only reads them.  Carrying a plain value
    object with the same names keeps ``mcp`` an optional extra of this library
    rather than an import its core needs.
    """

    token: str
    client_id: str
    scopes: List[str]
    expires_at: Optional[int]
    resource: Optional[str]
    subject: Optional[str]
    claims: Optional[Mapping[str, Any]]


# --- mint / revoke -----------------------------------------------------------


class LocalTokenDigest:
    """The digest of a raw token (one implementation, both tracks)."""

    @staticmethod
    def of(token: str) -> str:
        """SHA-256 hex of *token*; a lookup value, not a comparison."""
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def mint() -> str:
        """A fresh opaque token value."""
        return secrets.token_urlsafe(TOKEN_BYTES)


class LocalTokenIssuer:
    """Mint and revoke opaque tokens (synchronous track).

    ``token_model`` selects the row class: the shipped :class:`LocalToken` by
    default, or an application's own model with the same table surface.  Pass
    the identical value to the verifier that reads those rows.
    """

    @classmethod
    def issue(
        cls,
        user_id: int,
        scopes: Iterable[str],
        *,
        expires_at: Optional[datetime] = None,
        token_model: Any = LocalToken,
    ) -> IssuedLocalToken:
        """Store a new token and return the raw value exactly once."""
        raw = LocalTokenDigest.mint()
        stamp = _aware(expires_at)
        row = token_model(
            user_id=user_id,
            token_hash=LocalTokenDigest.of(raw),
            scopes=LocalScopes.join(scopes),
            expires_at=stamp,
        )
        row.save()
        return IssuedLocalToken(
            token=raw,
            token_id=row.id,
            user_id=user_id,
            scopes=LocalScopes.split(row.scopes),
            expires_at=_aware(row.expires_at),
        )

    @classmethod
    def revoke(
        cls,
        token_id: Optional[int] = None,
        *,
        token: Optional[str] = None,
        now: Optional[datetime] = None,
        token_model: Any = LocalToken,
    ) -> int:
        """Mark one token revoked; returns how many rows changed.

        Either the row id or the raw token identifies it.  Revocation is a
        write, not a delete: the audit trail keeps saying the credential
        existed and when it stopped being accepted.
        """
        stamp = _aware(now) or _now()
        rows = cls._resolve(token_model, token_id, token)
        for row in rows:
            row.revoked_at = stamp
            row.save()
        return len(rows)

    @staticmethod
    def _resolve(model, token_id: Optional[int], token: Optional[str]) -> List[Any]:
        if token_id is not None:
            found = model.find_one(token_id)
            return [found] if found is not None else []
        if token:
            return list(
                model.query().where(model.c.token_hash == LocalTokenDigest.of(token)).all()
            )
        raise ValueError("revoke needs a token id or the raw token")


class AsyncLocalTokenIssuer:
    """Async twin of :class:`LocalTokenIssuer`.

    ``token_model`` selects the row class (:class:`AsyncLocalToken` by default);
    it must offer the same surface on the asynchronous rail.
    """

    @classmethod
    async def issue(
        cls,
        user_id: int,
        scopes: Iterable[str],
        *,
        expires_at: Optional[datetime] = None,
        token_model: Any = AsyncLocalToken,
    ) -> IssuedLocalToken:
        raw = LocalTokenDigest.mint()
        stamp = _aware(expires_at)
        row = token_model(
            user_id=user_id,
            token_hash=LocalTokenDigest.of(raw),
            scopes=LocalScopes.join(scopes),
            expires_at=stamp,
        )
        await row.save()
        return IssuedLocalToken(
            token=raw,
            token_id=row.id,
            user_id=user_id,
            scopes=LocalScopes.split(row.scopes),
            expires_at=_aware(row.expires_at),
        )

    @classmethod
    async def revoke(
        cls,
        token_id: Optional[int] = None,
        *,
        token: Optional[str] = None,
        now: Optional[datetime] = None,
        token_model: Any = AsyncLocalToken,
    ) -> int:
        stamp = _aware(now) or _now()
        rows = await cls._resolve(token_model, token_id, token)
        for row in rows:
            row.revoked_at = stamp
            await row.save()
        return len(rows)

    @staticmethod
    async def _resolve(model, token_id: Optional[int], token: Optional[str]) -> List[Any]:
        if token_id is not None:
            found = await model.find_one(token_id)
            return [found] if found is not None else []
        if token:
            return list(
                await model.query()
                .where(model.c.token_hash == LocalTokenDigest.of(token))
                .all()
            )
        raise ValueError("revoke needs a token id or the raw token")


# --- verification -----------------------------------------------------------


class LocalTokenVerifier:
    """Verify a token against its row and the account (synchronous).

    Every call re-reads both: a digest match is not a statement that the
    credential is still usable.  The token's ``expires_at`` and ``revoked_at``
    are checked before the account row, so a retired credential costs one query.

    :param accounts: reads the account row (``AsyncUserAccountSource`` or the
        application's own source).
    :param resource: the deployment's resource identifier, placed on the
        returned principal and on the SDK-shaped access token.  The MCP SDK
        compares an access token's ``resource`` with the server's own and
        rejects a mismatch, so a resource server names itself here instead of
        wrapping the verifier.  Empty means "not declared".
    :param token_model: the row class to read.  Defaults to :class:`LocalToken`;
        a deployment that keeps its tokens in its own model passes that model
        instead and gets the identical answer shape (``id``, ``user_id``,
        ``token_hash``, ``scopes``, ``expires_at``, ``revoked_at`` and a ``c``
        proxy selecting by ``token_hash``).
    """

    def __init__(
        self,
        accounts: SessionAccountSource,
        *,
        resource: str = "",
        token_model: Any = LocalToken,
    ) -> None:
        self._accounts = accounts
        self._resource = resource or ""
        self._tokens = token_model

    @property
    def resource(self) -> str:
        """The resource identifier this verifier stamps on its answers."""
        return self._resource

    @property
    def token_model(self) -> Any:
        """The row class this verifier reads."""
        return self._tokens

    def verify(
        self, token: str, *, now: Optional[datetime] = None
    ) -> Optional[LocalTokenPrincipal]:
        """The principal *token* names, or ``None``."""
        if not token:
            return None
        rows = (
            self._tokens.query()
            .where(self._tokens.c.token_hash == LocalTokenDigest.of(token))
            .all()
        )
        if not rows:
            return None
        return self._principal(rows[0], now=now)

    def _principal(self, row: Any, *, now: Optional[datetime]) -> Optional[LocalTokenPrincipal]:
        stamp = _aware(now) or _now()
        if _aware(row.revoked_at) is not None:
            return None
        expires = _aware(row.expires_at)
        if expires is not None and expires <= stamp:
            return None
        state = self._accounts.load(str(row.user_id))
        if state is None or state.status != ACTIVE_STATUS:
            return None
        return LocalTokenPrincipal(
            subject=str(row.user_id),
            scopes=LocalScopes.split(row.scopes),
            expires_at=int(expires.timestamp()) if expires else None,
            token_id=str(row.id),
            resource=self._resource,
        )

    def verify_token(
        self, token: str, *, now: Optional[datetime] = None
    ) -> Optional[LocalAccessToken]:
        """The SDK-shaped view of :meth:`verify`."""
        principal = self.verify(token, now=now)
        return None if principal is None else self._access(principal, token)

    @staticmethod
    def _access(principal: LocalTokenPrincipal, token: str) -> LocalAccessToken:
        return LocalAccessToken(
            token=token,
            client_id=principal.client_id,
            scopes=sorted(principal.scopes),
            expires_at=principal.expires_at,
            resource=principal.resource,
            subject=principal.subject,
            claims={"iss": principal.issuer},
        )

    def metadata(self) -> None:
        """No authorization server to advertise: this service mints its own."""
        return None


class AsyncLocalTokenVerifier:
    """Async twin of :class:`LocalTokenVerifier`.

    This is the object an MCP or REST surface of another application wires in
    where it expected a ``CredentialSource``: ``verify`` answers the principal,
    ``verify_token`` answers the SDK's shape and ``metadata()`` says there is no
    issuer to discover.  ``resource`` is the deployment's resource identifier,
    carried on both answers; the MCP SDK refuses an access token whose
    ``resource`` disagrees with its own.  ``token_model`` injects the row class
    (:class:`AsyncLocalToken` by default) with the surface named in
    :class:`LocalTokenVerifier`.
    """

    def __init__(
        self,
        accounts: AsyncSessionAccountSource,
        *,
        resource: str = "",
        token_model: Any = AsyncLocalToken,
    ) -> None:
        self._accounts = accounts
        self._resource = resource or ""
        self._tokens = token_model

    @property
    def resource(self) -> str:
        """The resource identifier this verifier stamps on its answers."""
        return self._resource

    @property
    def token_model(self) -> Any:
        """The row class this verifier reads."""
        return self._tokens

    async def verify(
        self, token: str, *, now: Optional[datetime] = None
    ) -> Optional[LocalTokenPrincipal]:
        if not token:
            return None
        rows = (
            await self._tokens.query()
            .where(self._tokens.c.token_hash == LocalTokenDigest.of(token))
            .all()
        )
        if not rows:
            return None
        return await self._principal(rows[0], now=now)

    async def _principal(
        self, row: Any, *, now: Optional[datetime]
    ) -> Optional[LocalTokenPrincipal]:
        stamp = _aware(now) or _now()
        if _aware(row.revoked_at) is not None:
            return None
        expires = _aware(row.expires_at)
        if expires is not None and expires <= stamp:
            return None
        state = await self._accounts.load(str(row.user_id))
        if state is None or state.status != ACTIVE_STATUS:
            return None
        return LocalTokenPrincipal(
            subject=str(row.user_id),
            scopes=LocalScopes.split(row.scopes),
            expires_at=int(expires.timestamp()) if expires else None,
            token_id=str(row.id),
            resource=self._resource,
        )

    async def verify_token(
        self, token: str, *, now: Optional[datetime] = None
    ) -> Optional[LocalAccessToken]:
        principal = await self.verify(token, now=now)
        return None if principal is None else self._access(principal, token)

    @staticmethod
    def _access(principal: LocalTokenPrincipal, token: str) -> LocalAccessToken:
        return LocalAccessToken(
            token=token,
            client_id=principal.client_id,
            scopes=sorted(principal.scopes),
            expires_at=principal.expires_at,
            resource=principal.resource,
            subject=principal.subject,
            claims={"iss": principal.issuer},
        )

    def metadata(self) -> None:
        return None


class LocalTokenExpiry:
    """Parse the CLI's ``--expires`` value into an absolute instant.

    Two accepted forms, because both are what an operator has in hand:

    * a duration with a unit — ``30m``, ``12h``, ``7d``, ``4w``;
    * an ISO-8601 instant — ``2027-01-01T00:00:00`` (read as UTC when it has
      no offset).
    """

    UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}

    @classmethod
    def parse(cls, value: Optional[str], *, now: Optional[datetime] = None) -> Optional[datetime]:
        text = (value or "").strip()
        if not text:
            return None
        stamp = _aware(now) or _now()
        unit = text[-1].lower()
        if unit in cls.UNITS and text[:-1].isdigit():
            return stamp + timedelta(seconds=int(text[:-1]) * cls.UNITS[unit])
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(
                f"{value!r} is neither a duration (30m, 12h, 7d) nor an ISO-8601 instant"
            ) from exc
        return _aware(parsed)


__all__ = [
    "AsyncLocalToken",
    "AsyncLocalTokenIssuer",
    "AsyncLocalTokenVerifier",
    "HASH_LENGTH",
    "IssuedLocalToken",
    "LOCAL_ISSUER",
    "LocalAccessToken",
    "LocalScopes",
    "LocalToken",
    "LocalTokenDigest",
    "LocalTokenExpiry",
    "LocalTokenIssuer",
    "LocalTokenPrincipal",
    "LocalTokenVerifier",
    "SCOPES_LENGTH",
    "SELF_ISSUED",
    "TABLE_NAME",
    "TOKEN_BYTES",
]
