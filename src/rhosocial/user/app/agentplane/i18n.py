# src/rhosocial/user/app/agentplane/i18n.py
"""Locale policy and catalogue loading for the agentplane application.

The generic locale policy, negotiation and runtime ``.po`` loading live in
:mod:`rhosocial.user.app.local.i18n`; the agentplane application reuses that
implementation unchanged so the two shells cannot drift apart.
"""

from rhosocial.user.app.local.i18n import (
    AUTO,
    DEFAULT_LOCALE,
    FIXED,
    LOCALE_COOKIE,
    LOCALES_DIR,
    RTL_LOCALES,
    SUPPORTED_LOCALES,
    LocalePolicy,
    Locales,
    locale_tag,
    normalize_locale,
    preferred_locale,
    resolve_locale,
    text_direction,
    translations,
)

__all__ = [
    "AUTO",
    "DEFAULT_LOCALE",
    "FIXED",
    "LOCALE_COOKIE",
    "LOCALES_DIR",
    "RTL_LOCALES",
    "SUPPORTED_LOCALES",
    "LocalePolicy",
    "Locales",
    "locale_tag",
    "normalize_locale",
    "preferred_locale",
    "resolve_locale",
    "text_direction",
    "translations",
]
