# src/rhosocial/user/models/identity/models.py
"""User — the minimal identity row.

One row per user: an id, timestamps and the session epoch. Attributes such as
username, email, display name and status live in an application-owned profile
table that references this row by ``user_id``.

``session_epoch`` is the revocation mechanism of a stateless session cookie:
a signed cookie carries the epoch it was issued under, and every verification
re-reads this row. A password change, a rotation or a deactivation bumps the
epoch, so every cookie issued before that moment stops matching the row.
"""

from typing import ClassVar

try:
    from typing import Annotated
except ImportError:  # Python 3.8
    from typing_extensions import Annotated

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base import UseConstraint, UseSqlType
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.backend.expression import ColumnDefaultConstraint
from rhosocial.activerecord.backend.expression.types import IntegerType
from rhosocial.activerecord.field import IntegerPKMixin, DefaultTimestampMixin

from ..._sources import register_source

#: Every new account starts at zero; the first credential or deactivation
#: moves it to one or more.
INITIAL_SESSION_EPOCH = 0


@register_source("identity")
class User(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """A person. Carries identity, timestamps and the session epoch."""
    @classmethod
    def table_name(cls):
        return "users"


    session_epoch: Annotated[
        int,
        UseSqlType(IntegerType()),
        UseConstraint(ColumnDefaultConstraint, value=INITIAL_SESSION_EPOCH),
    ] = INITIAL_SESSION_EPOCH

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncUser(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`User`."""
    @classmethod
    def table_name(cls):
        return "users"


    session_epoch: Annotated[
        int,
        UseSqlType(IntegerType()),
        UseConstraint(ColumnDefaultConstraint, value=INITIAL_SESSION_EPOCH),
    ] = INITIAL_SESSION_EPOCH

    c: ClassVar[FieldProxy] = FieldProxy()


# --- DDL ----------------------------------------------------------------------
