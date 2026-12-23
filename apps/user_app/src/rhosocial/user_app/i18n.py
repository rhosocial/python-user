# apps/user_app/src/rhosocial/user_app/i18n.py
"""Locale resolution and runtime catalog loading for the default application.

The catalogs are ``.po`` files shipped with the package; they are compiled to
an in-memory ``.mo`` image at load time so development does not need a build
step. A deployment may switch to precompiled ``.mo`` files later without
changing callers.

Locale precedence is cookie, then ``Accept-Language``, then English.
"""

from __future__ import annotations

import gettext
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po
from rhosocial.agentplane.core.locale import LocalePolicy

from .settings import Settings

#: The languages this application ships. English is the source language.
SUPPORTED_LOCALES: tuple[str, ...] = ("en", "zh_CN", "ar", "fr", "ru", "es")

#: The fallback when neither the cookie nor the request names a supported language.
DEFAULT_LOCALE = "en"

#: The host-scoped preference cookie; the tracker reads the same name.
LOCALE_COOKIE = "RHOSOCIAL_LOCALE"

#: Where the package keeps its catalogs.
LOCALES_DIR = Path(__file__).resolve().parent / "locales"

#: Right-to-left languages; the base template flips the document direction.
RTL_LOCALES: frozenset[str] = frozenset({"ar"})


class Locales:
    """The application's language policy, built from its settings.

    One ``LocalePolicy`` decides negotiation, the catalogue for a tag and the
    document direction; this class only says where the catalogues are and how a
    deployment's settings become that policy.
    """

    @classmethod
    def policy(cls, settings: Settings | None = None) -> LocalePolicy:
        """Packaged catalogues first, then any extra directories."""
        extra = settings.locales_extra if settings is not None else ""
        mode = settings.locale_mode if settings is not None else "auto"
        fixed = settings.locale if settings is not None else DEFAULT_LOCALE
        extras = [part.strip() for part in str(extra).split(",") if part.strip()]
        return LocalePolicy.discover(
            [LOCALES_DIR, *extras],
            mode=str(mode),
            default=DEFAULT_LOCALE,
            fixed=str(fixed),
            cookie=LOCALE_COOKIE,
        )


def normalize_locale(value: str | None) -> str | None:
    """Map a BCP 47-ish tag onto one of the shipped locales, or ``None``.

    Exact primary subtags win; close languages fall back to the alias table;
    everything else returns ``None`` so the caller can use English.
    """
    matched = Locales.policy().match(value)
    return matched.replace("-", "_") if matched else None


def text_direction(locale: str | None) -> str:
    """The ``dir`` attribute matching a catalogue name or a tag."""
    return Locales.policy().direction(locale)


def locale_tag(locale: str) -> str:
    """The wire/profile form of an internal catalogue name."""
    return "zh-CN" if locale == "zh_CN" else locale


def _quality(part: str) -> float:
    """The q-value of one ``Accept-Language`` entry."""
    for parameter in part.split(";")[1:]:
        key, _, value = parameter.strip().partition("=")
        if key.lower() != "q":
            continue
        try:
            return float(value)
        except ValueError:
            return 0.0
    return 1.0


def preferred_locale(header: str | None) -> str | None:
    """The best supported locale named by ``Accept-Language``."""
    if not header:
        return None
    candidates: list[tuple[float, int, str]] = []
    for index, raw in enumerate(header.split(",")):
        tag = raw.strip().split(";", 1)[0]
        locale = normalize_locale(tag)
        if locale is None:
            continue
        quality = _quality(raw)
        if quality > 0:
            candidates.append((quality, index, locale))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (-item[0], item[1]))
    return candidates[0][2]


def resolve_locale(cookie: str | None, accept_language: str | None) -> str:
    """Cookie wins, then the browser's preference list, then English."""
    return (
        normalize_locale(cookie) or preferred_locale(accept_language) or DEFAULT_LOCALE
    )


@lru_cache(maxsize=len(SUPPORTED_LOCALES))
def translations(locale: str) -> gettext.NullTranslations:
    """Load one locale from its ``.po`` catalog; English needs no catalog."""
    if locale == DEFAULT_LOCALE:
        return gettext.NullTranslations()
    path = LOCALES_DIR / locale / "LC_MESSAGES" / "messages.po"
    if not path.is_file():
        return gettext.NullTranslations()
    with path.open("rb") as stream:
        catalog = read_po(stream)
    buffer = BytesIO()
    write_mo(buffer, catalog)
    buffer.seek(0)
    return gettext.GNUTranslations(buffer)


__all__ = [
    "DEFAULT_LOCALE",
    "LOCALES_DIR",
    "LOCALE_COOKIE",
    "RTL_LOCALES",
    "SUPPORTED_LOCALES",
    "locale_tag",
    "normalize_locale",
    "preferred_locale",
    "resolve_locale",
    "text_direction",
    "translations",
]
