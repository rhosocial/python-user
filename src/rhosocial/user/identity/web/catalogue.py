# src/rhosocial/user/identity/web/catalogue.py
"""The login surface's own strings, in the six shipped languages.

The library carries the strings its page renders; the host application keeps
the strings *its* shell renders.  That split is why the page receives a
pre-translated :class:`LocalLoginTexts` value instead of calling the host's
``gettext``: the host's catalogue is the host's business, and a surface mounted
into seven different applications must not depend on any of them having copied
these msgids.

The catalogues are ``.po`` files shipped with this package (``en`` is the
source).  Loading prefers a precompiled ``.mo`` next to the ``.po`` and falls
back to compiling the ``.po`` in memory with Babel — the same choice the shipped
application makes, so development needs no build step.  Both Babel and the web
framework stay optional imports: with neither installed the surface simply
renders English.
"""

from __future__ import annotations

import gettext
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Dict, Mapping, Optional

from .locale import DEFAULT_LOCALE, SUPPORTED_LOCALES
from .errors import (
    CSRF_INVALID as CSRF_INVALID_CODE,
    INVALID_CREDENTIALS as INVALID_CREDENTIALS_CODE,
    POST_REQUIRED as POST_REQUIRED_CODE,
    USER_DISABLED as USER_DISABLED_CODE,
)

#: The msgids this surface renders (English is the source language).
SIGN_IN = "Sign in"
INTRO = "Sign in with your username and password."
USERNAME = "Username"
PASSWORD = "Password"
INVALID_CREDENTIALS = "Invalid username or password."
USER_DISABLED = "This account is disabled."
CSRF_INVALID = "The CSRF token is missing or mismatched."
POST_REQUIRED = "This action requires a POST request."
INTERNAL_ERROR = "An internal error occurred. Please try again."

#: Where the package keeps its catalogues.
LOCALES_DIR = Path(__file__).resolve().parent / "locales"

#: Error code -> catalogue msgid, for the codes the surface itself emits.
MESSAGE_IDS = {
    INVALID_CREDENTIALS_CODE: INVALID_CREDENTIALS,
    USER_DISABLED_CODE: USER_DISABLED,
    CSRF_INVALID_CODE: CSRF_INVALID,
    POST_REQUIRED_CODE: POST_REQUIRED,
}


class LocalLoginCatalogue:
    """Compiled catalogues of the login strings, cached per instance.

    One instance lives on the surface, so the cache is request-safe and there
    is no module-level mutable state.
    """

    def __init__(self, directory: Optional[Path] = None) -> None:
        self._directory = Path(directory) if directory is not None else LOCALES_DIR
        self._cache: Dict[str, gettext.NullTranslations] = {}

    def translations(self, locale: str) -> gettext.NullTranslations:
        """The catalogue for *locale*, English when none is shipped."""
        matched = locale if locale in SUPPORTED_LOCALES else DEFAULT_LOCALE
        cached = self._cache.get(matched)
        if cached is not None:
            return cached
        compiled = self._load(matched)
        self._cache[matched] = compiled
        return compiled

    def _load(self, locale: str) -> gettext.NullTranslations:
        if locale == DEFAULT_LOCALE:
            return gettext.NullTranslations()
        source = self._directory / locale / "LC_MESSAGES" / "messages.po"
        compiled = source.with_suffix(".mo")
        if compiled.is_file():
            with compiled.open("rb") as stream:
                return gettext.GNUTranslations(stream)
        if not source.is_file():
            return gettext.NullTranslations()
        try:
            from babel.messages.mofile import write_mo
            from babel.messages.pofile import read_po
        except ImportError:  # the [web] extra is not installed
            return gettext.NullTranslations()
        with source.open("rb") as stream:
            catalog = read_po(stream)
        buffer = BytesIO()
        write_mo(buffer, catalog)
        buffer.seek(0)
        return gettext.GNUTranslations(buffer)


@dataclass(frozen=True)
class LocalLoginTexts:
    """Every string the login page writes, already in the reader's language."""

    sign_in: str
    intro: str
    username: str
    password: str
    messages: Mapping[str, str] = field(default_factory=dict)

    @classmethod
    def for_locale(
        cls, locale: str, catalogue: Optional[LocalLoginCatalogue] = None
    ) -> "LocalLoginTexts":
        """Translate the shipped strings into *locale*."""
        translations = (catalogue or LocalLoginCatalogue()).translations(locale)
        return cls(
            sign_in=translations.gettext(SIGN_IN),
            intro=translations.gettext(INTRO),
            username=translations.gettext(USERNAME),
            password=translations.gettext(PASSWORD),
            messages={
                code: translations.gettext(msgid) for code, msgid in MESSAGE_IDS.items()
            },
        )

    def message(self, code: str) -> str:
        """The text of one stable error code, generic when unknown."""
        return self.messages.get(code) or self.messages.get(
            "common.internal_error", INTERNAL_ERROR
        )


__all__ = [
    "CSRF_INVALID",
    "DEFAULT_LOCALE",
    "INTERNAL_ERROR",
    "INTRO",
    "INVALID_CREDENTIALS",
    "LOCALES_DIR",
    "LocalLoginCatalogue",
    "LocalLoginTexts",
    "MESSAGE_IDS",
    "PASSWORD",
    "POST_REQUIRED",
    "SIGN_IN",
    "SUPPORTED_LOCALES",
    "USERNAME",
    "USER_DISABLED",
]
