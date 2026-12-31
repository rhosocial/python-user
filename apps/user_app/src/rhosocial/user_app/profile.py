# apps/user_app/src/rhosocial/user_app/profile.py
"""The application's profile wiring around the library's optional module.

The table and its helpers are the framework's
:mod:`rhosocial.user.models.identity.profile` (``user_infos``: ``user_id``, unique
``username``/``email``, ``display_name`` and ``status``).  This module imports
it so the table is part of the application's registered schema, and adds the
application-level connections the library cannot own: the RBAC policy label
resolver, the identity-erasure purge hooks and the policy import hooks.

Applications that want their own attribute set keep the same key shape and pass
their model to the helpers' ``model=`` parameter; they do not need this module.
"""

from rhosocial.user.models.identity.profile import (  # noqa: F401  (registers user_infos)
    AccountRecord,
    AsyncProfileRecord,
    AsyncUserInfo,
    DEFAULT_STATUS,
    EMAIL_LENGTH,
    ProfileRecord,
    STATUSES,
    STATUS_LENGTH,
    TABLE_NAME,
    USERNAME_LENGTH,
    UserInfo,
    create_account,
    create_account_async,
    create_user,
    create_user_async,
    delete_user,
    delete_user_async,
    find_by_email,
    find_by_email_async,
    find_by_username,
    find_by_username_async,
    set_profile_status,
    set_profile_status_async,
    update_identity,
    update_identity_async,
    user_info,
    user_info_async,
)
from rhosocial.user.models.identity.deletion import register_purge_hooks
from rhosocial.user.rbac.policy import register_user_import, register_user_label_resolver


# --- application registration -------------------------------------------------


def _profile_labels():
    """Policy export labels: local user id -> username."""
    return {row.user_id: row.username for row in UserInfo.query().all()}


def _purge_profile(user) -> int:
    return UserInfo.query().where(UserInfo.c.user_id == user.id).delete_all()


async def _purge_profile_async(user) -> int:
    return await (
        AsyncUserInfo.query().where(AsyncUserInfo.c.user_id == user.id).delete_all()
    )


register_user_label_resolver(_profile_labels)
register_purge_hooks(_purge_profile, _purge_profile_async)


def _resolve_profile_label(label: str):
    from rhosocial.user.models.identity.models import User

    UserInfo.__backend__ = User.backend()
    row = UserInfo.find_one(UserInfo.c.username == label)
    return row.user_id if row is not None else None


def _create_profile_label(label: str):
    return create_user(label, f"{label}@imported.local").id


register_user_import(_resolve_profile_label, _create_profile_label)


__all__ = [
    "AccountRecord",
    "AsyncProfileRecord",
    "AsyncUserInfo",
    "DEFAULT_STATUS",
    "EMAIL_LENGTH",
    "ProfileRecord",
    "STATUSES",
    "STATUS_LENGTH",
    "TABLE_NAME",
    "USERNAME_LENGTH",
    "UserInfo",
    "create_account",
    "create_account_async",
    "create_user",
    "create_user_async",
    "delete_user",
    "delete_user_async",
    "find_by_email",
    "find_by_email_async",
    "find_by_username",
    "find_by_username_async",
    "set_profile_status",
    "set_profile_status_async",
    "update_identity",
    "update_identity_async",
    "user_info",
    "user_info_async",
]
