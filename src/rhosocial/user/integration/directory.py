# src/rhosocial/user/integration/directory.py
"""The directory snapshot contract: protocol-independent value objects.

A control plane publishes the organisation it owns as one
:class:`DirectorySnapshot`; a client applies that snapshot to its own tables.
Neither side knows how the other speaks: these are frozen dataclasses, and JSON
is the only thing they share.

The snapshot is **state plus a deletion log**, not a log of changes:

- ``users`` / ``groups`` / ``memberships`` / ``permissions`` describe the
  current directory and are sent whole, even when ``since`` is set;
- ``deletions`` is the append-only tombstone list, and ``since`` (epoch
  microseconds) narrows exactly that list;
- ``version`` is the newest instant the source has seen. A client passes it
  back as ``since`` to receive only the tombstones it has not applied yet.

An addition or an update needs no log entry: the row itself carries
``updated_at``, so "what is newer than ``since``" is answerable from the rows.
A deletion cannot be answered that way -- the row is gone -- which is why the
tombstone table exists and why ``since`` filters deletions only.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional, Protocol, Tuple

#: The deletion tombstone entity types this contract defines.
ENTITY_USER = "user"
ENTITY_GROUP = "group"
ENTITY_MEMBERSHIP = "membership"


@dataclass(frozen=True)
class DirectoryUser:
    """One account; repeated once per external identity it is linked to.

    A user with no external identity is still listed, with ``provider`` and
    ``subject`` empty, so a client never has to guess that the account exists.
    """

    user_id: int
    subject: str
    provider: str
    display_name: str
    status: str
    roles: Tuple[str, ...] = ()

    def to_dict(self) -> dict:
        """This row as JSON-ready data."""
        return {
            "user_id": self.user_id,
            "subject": self.subject,
            "provider": self.provider,
            "display_name": self.display_name,
            "status": self.status,
            "roles": list(self.roles),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "DirectoryUser":
        """The row ``to_dict`` produced, parsed back."""
        return cls(
            user_id=int(data["user_id"]),
            subject=str(data["subject"]),
            provider=str(data["provider"]),
            display_name=str(data["display_name"]),
            status=str(data["status"]),
            roles=tuple(str(role) for role in data.get("roles") or ()),
        )


@dataclass(frozen=True)
class DirectoryGroup:
    """One group, its place in the hierarchy and the roles it carries."""

    group_id: int
    name: str
    parent_id: Optional[int]
    roles: Tuple[str, ...] = ()

    def to_dict(self) -> dict:
        """This row as JSON-ready data."""
        return {
            "group_id": self.group_id,
            "name": self.name,
            "parent_id": self.parent_id,
            "roles": list(self.roles),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "DirectoryGroup":
        """The row ``to_dict`` produced, parsed back."""
        parent = data.get("parent_id")
        return cls(
            group_id=int(data["group_id"]),
            name=str(data["name"]),
            parent_id=None if parent is None else int(parent),
            roles=tuple(str(role) for role in data.get("roles") or ()),
        )


@dataclass(frozen=True)
class DirectoryMembership:
    """One account's membership in one group."""

    group_id: int
    user_id: int

    def to_dict(self) -> dict:
        """This row as JSON-ready data."""
        return {"group_id": self.group_id, "user_id": self.user_id}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "DirectoryMembership":
        """The row ``to_dict`` produced, parsed back."""
        return cls(group_id=int(data["group_id"]), user_id=int(data["user_id"]))


@dataclass(frozen=True)
class PermissionCatalogEntry:
    """One permission in the catalogue: the vocabulary roles are made of."""

    name: str
    resource: str
    action: str
    effect: str

    def to_dict(self) -> dict:
        """This row as JSON-ready data."""
        return {
            "name": self.name,
            "resource": self.resource,
            "action": self.action,
            "effect": self.effect,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PermissionCatalogEntry":
        """The row ``to_dict`` produced, parsed back."""
        return cls(
            name=str(data["name"]),
            resource=str(data["resource"]),
            action=str(data["action"]),
            effect=str(data["effect"]),
        )


@dataclass(frozen=True)
class DirectoryDeletion:
    """One thing that was deleted: its type, its id and when it happened.

    ``entity_id`` is the source's own identifier rendered as a string. A
    ``membership`` names both ends as ``"<group_id>:<user_id>"``.
    """

    entity_type: str
    entity_id: str
    occurred_at: str

    def to_dict(self) -> dict:
        """This row as JSON-ready data."""
        return {
            "entity_type": self.entity_type,
            "entity_id": self.entity_id,
            "occurred_at": self.occurred_at,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "DirectoryDeletion":
        """The row ``to_dict`` produced, parsed back."""
        return cls(
            entity_type=str(data["entity_type"]),
            entity_id=str(data["entity_id"]),
            occurred_at=str(data["occurred_at"]),
        )


@dataclass(frozen=True)
class DirectorySnapshot:
    """One answer: the directory as it is, plus the tombstones after ``since``.

    ``version`` is the newest instant the source has seen, in epoch
    microseconds; ``full`` says whether the answer was asked for from the
    beginning (``since == 0``).
    """

    version: int
    full: bool
    users: Tuple[DirectoryUser, ...] = ()
    groups: Tuple[DirectoryGroup, ...] = ()
    memberships: Tuple[DirectoryMembership, ...] = ()
    permissions: Tuple[PermissionCatalogEntry, ...] = ()
    deletions: Tuple[DirectoryDeletion, ...] = ()

    def to_dict(self) -> dict:
        """This snapshot as JSON-ready data, in the contract's field order."""
        return {
            "version": self.version,
            "full": self.full,
            "users": [user.to_dict() for user in self.users],
            "groups": [group.to_dict() for group in self.groups],
            "memberships": [item.to_dict() for item in self.memberships],
            "permissions": [entry.to_dict() for entry in self.permissions],
            "deletions": [deletion.to_dict() for deletion in self.deletions],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "DirectorySnapshot":
        """The snapshot ``to_dict`` produced, parsed back."""
        return cls(
            version=int(data["version"]),
            full=bool(data["full"]),
            users=tuple(
                DirectoryUser.from_dict(item) for item in data.get("users") or ()
            ),
            groups=tuple(
                DirectoryGroup.from_dict(item) for item in data.get("groups") or ()
            ),
            memberships=tuple(
                DirectoryMembership.from_dict(item)
                for item in data.get("memberships") or ()
            ),
            permissions=tuple(
                PermissionCatalogEntry.from_dict(item)
                for item in data.get("permissions") or ()
            ),
            deletions=tuple(
                DirectoryDeletion.from_dict(item)
                for item in data.get("deletions") or ()
            ),
        )


class DirectorySource(Protocol):
    """What a snapshot consumer needs from a control plane.

    Async only: this is the shape of the *client* the projector is handed, and
    the projector's async track is the one that talks to a control plane over
    HTTP. There is deliberately no sync twin -- a Protocol describes a
    capability, and duplicating it would only duplicate a type, not behaviour.
    A synchronous consumer supplies its own object with a ``def snapshot``.
    """

    async def snapshot(self, since: int = 0) -> DirectorySnapshot:
        """The directory, with the tombstones recorded after ``since``."""
        ...


__all__ = [
    "ENTITY_USER",
    "ENTITY_GROUP",
    "ENTITY_MEMBERSHIP",
    "DirectoryUser",
    "DirectoryGroup",
    "DirectoryMembership",
    "PermissionCatalogEntry",
    "DirectoryDeletion",
    "DirectorySnapshot",
    "DirectorySource",
]
