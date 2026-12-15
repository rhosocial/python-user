# src/rhosocial/user/identity/__init__.py
"""Identity domain: the stable anchor only.

Importing this package registers the ``users`` table: one row per user, with an
id and timestamps. It intentionally has no profile, credential or relation
fields; applications attach their own tables through a derived model.

Optional framework modules register their tables only when imported:

- :mod:`rhosocial.user.identity.password` -- ``password_auths``;
- :mod:`rhosocial.user.identity.federation` -- ``external_identities``;
- :mod:`rhosocial.user.identity.deletion` -- the erasure workflow.

Applications attach their own profile and preference tables to this anchor by
deriving the model and mixing in relations; see the shipped example application
for a complete reference.
"""

from .models import User, AsyncUser  # registers users + its field declarations

__all__ = ["User", "AsyncUser"]
