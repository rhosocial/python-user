# src/rhosocial/user/identity/models.py
"""User — the minimal identity row.

One row per user: an id and timestamps. Attributes such as username, email,
display name and status live in the optional example profile
(:mod:`rhosocial.user.identity.profile`).
"""

from typing import ClassVar, Optional

try:
    from typing import Annotated
except ImportError:  # Python 3.8
    from typing_extensions import Annotated

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base import (
    IdentityAttribute,
    UseColumnAttributes,
    UseSqlType,
)
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.field import IntegerPKMixin, DefaultTimestampMixin
from rhosocial.activerecord.backend.expression.types import (
    IntegerType,
)

from .._sources import register_source


@register_source("identity")
class User(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """A person. Carries nothing but identity and timestamps."""
    @classmethod
    def table_name(cls):
        return "users"

    id: Annotated[
        Optional[int],
        UseSqlType(IntegerType()),
        UseColumnAttributes(IdentityAttribute()),
    ] = None

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncUser(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`User`."""
    @classmethod
    def table_name(cls):
        return "users"

    id: Annotated[
        Optional[int],
        UseSqlType(IntegerType()),
        UseColumnAttributes(IdentityAttribute()),
    ] = None

    c: ClassVar[FieldProxy] = FieldProxy()


# --- DDL ----------------------------------------------------------------------
