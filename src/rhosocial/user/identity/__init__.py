# src/rhosocial/user/identity/__init__.py
"""Identity domain: the stable anchor only.

Importing this package registers the ``users`` table: one row per user, with an
id and timestamps. It intentionally has no profile, credential or relation
fields; applications attach their own tables through a derived model.

Optional framework modules register their tables only when imported:

- :mod:`rhosocial.user.models.identity.profile` -- ``user_infos`` (username, email,
  display name, status) and its helpers;
- :mod:`rhosocial.user.models.identity.password` -- ``password_auths``;
- :mod:`rhosocial.user.models.identity.federation` -- ``external_identities``;
- :mod:`rhosocial.user.models.identity.token` -- ``local_tokens``;
- :mod:`rhosocial.user.models.identity.deletion` -- the erasure workflow.

Applications attach their own profile and preference tables to this anchor by
deriving the model and mixing in relations; the optional profile module is the
shipped example of that shape. See the shipped application for a complete reference.
"""

from ..models.identity.models import User, AsyncUser  # registers users + its field declarations

__all__ = ["User", "AsyncUser"]


def __getattr__(name: str):
    """Expose the optional profile through the documented import path.

    The profile stays opt-in: importing :mod:`rhosocial.user.identity` alone
    registers only ``users``.  ``from rhosocial.user.identity import UserInfo``
    is nevertheless a documented spelling, so the first such access imports the
    optional module and returns its model; nothing is registered before that.
    """
    if name in ("UserInfo", "AsyncUserInfo"):
        from ..models.identity import profile as _profile

        return getattr(_profile, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
