# src/rhosocial/user/identity/models.py
"""User — the minimal identity row.

One row per user: an id and timestamps. Attributes such as username, email,
display name and status live in an application-owned profile table that
references this row by ``user_id``.
"""

from typing import ClassVar

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.field import IntegerPKMixin, DefaultTimestampMixin

from .._sources import register_source


@register_source("identity")
class User(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """A person. Carries nothing but identity and timestamps."""
    @classmethod
    def table_name(cls):
        return "users"


    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncUser(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`User`."""
    @classmethod
    def table_name(cls):
        return "users"


    c: ClassVar[FieldProxy] = FieldProxy()


# --- DDL ----------------------------------------------------------------------
