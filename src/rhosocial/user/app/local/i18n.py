# src/rhosocial/user/app/local/i18n.py
"""Locale resolution and runtime catalog loading for the local application.

The policy is self-contained: it does not import the agentplane framework or
any other application. The catalogs are ``.po`` files shipped with the
package; they are compiled to an in-memory ``.mo`` image at load time so
development does not need a build step.

Locale precedence is cookie, then ``Accept-Language``, then English.
"""

from __future__ import annotations

import gettext
from dataclasses import dataclass, field
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Mapping, Sequence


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

AUTO = "auto"
FIXED = "fixed"

_UN_LANGUAGES = ("en", "zh-CN", "ar", "fr", "ru", "es")

_NEIGHBOURS = {
    "pt": "es",
    "gl": "es",
    "ca": "es",
    "uk": "ru",
    "be": "ru",
    "fa": "ar",
    "ur": "ar",
}

_NAMES = {
    "en": "English",
    "zh-CN": "简体中文",
    "ar": "العربية",
    "fr": "Français",
    "ru": "Русский",
    "es": "Español",
}


@dataclass(frozen=True)
class LocalePolicy:
    """Which language to answer in, and how the page that carries it runs.

    The value object mirrors the contract the templates rely on: ``match``,
    ``catalog``, ``direction``, ``resolve``, ``switcher`` and ``languages``.
    """

    mode: str = AUTO
    default: str = "en"
    fixed: str = "en"
    available: frozenset[str] = frozenset({"en"})
    rtl: frozenset[str] = frozenset({"ar"})
    labels: Mapping[str, str] = field(default_factory=dict)
    cookie: str = LOCALE_COOKIE

    @staticmethod
    def canonical(tag: str | None) -> str | None:
        """A tag in its comparable form (``zh-tw`` -> ``zh-TW``), or ``None``."""
        text = (tag or "").strip().replace("_", "-")
        if not text:
            return None
        parts = [part for part in text.split("-") if part]
        if not parts:
            return None
        primary = parts[0].lower()
        region = next(
            (
                part.upper()
                for part in parts[1:]
                if len(part) in (2, 3) and part.isalpha()
            ),
            "",
        )
        return f"{primary}-{region}" if region else primary

    def match(self, tag: str | None) -> str | None:
        """The available language tag *tag* asks for, or ``None``."""
        canonical = self.canonical(tag)
        if canonical is None:
            return None
        primary = canonical.split("-")[0]
        if primary == "zh":
            wanted = "zh-CN"
        elif primary in _NEIGHBOURS:
            wanted = _NEIGHBOURS[primary]
        else:
            wanted = canonical
        if wanted in self.available:
            return wanted
        by_primary = sorted(
            tag for tag in self.available if tag.split("-")[0] == wanted.split("-")[0]
        )
        return by_primary[0] if by_primary else None

    def catalog(self, tag: str | None) -> str:
        """The gettext catalogue for *tag* (``zh-CN`` -> ``zh_CN``)."""
        matched = self.match(tag) or self.default
        return matched.replace("-", "_")

    def direction(self, tag: str | None) -> str:
        """``rtl`` for a right-to-left language, ``ltr`` otherwise."""
        canonical = self.canonical(tag) or self.default
        return "rtl" if canonical.split("-")[0] in self.rtl else "ltr"

    @staticmethod
    def order(accept_language: str | None) -> tuple[str, ...]:
        """The header's tags, best first, by quality; ``q=0`` drops a tag."""
        entries: list[tuple[float, int, str]] = []
        for position, part in enumerate((accept_language or "").split(",")):
            pieces = part.strip().split(";")
            tag = pieces[0].strip()
            if not tag:
                continue
            quality = 1.0
            for parameter in pieces[1:]:
                name, _, value = parameter.partition("=")
                if name.strip().lower() == "q":
                    try:
                        quality = float(value.strip())
                    except ValueError:
                        quality = 1.0
            quality = min(max(quality, 0.0), 1.0)
            if quality == 0.0:
                continue
            entries.append((-quality, position, tag))
        entries.sort()
        return tuple(tag for _q, _p, tag in entries)

    def resolve(
        self, *, cookie: str | None = None, accept_language: str | None = None
    ) -> str:
        """The language to answer in: cookie, then the header, then the default."""
        if self.mode == FIXED:
            return self.fixed
        chosen = self.match(cookie)
        if chosen is not None:
            return chosen
        for tag in self.order(accept_language):
            chosen = self.match(tag)
            if chosen is not None:
                return chosen
        return self.default

    def switcher(self) -> bool:
        """Whether the UI offers a language choice at all."""
        return self.mode == AUTO and len(self.available) > 1

    def name(self, tag: str) -> str:
        """A language's own name: override, built-in, then the tag itself."""
        return self.labels.get(tag) or _NAMES.get(tag) or tag

    def languages(self) -> tuple[tuple[str, str], ...]:
        """The switcher's entries, the six UN languages first in their order."""
        ordered = [tag for tag in _UN_LANGUAGES if tag in self.available]
        ordered += sorted(tag for tag in self.available if tag not in ordered)
        return tuple((tag, self.name(tag)) for tag in ordered)


class Locales:
    """Build the local application's language policy from its settings."""

    @classmethod
    def discover(
        cls,
        directories: Sequence[str | Path],
        *,
        mode: str = AUTO,
        default: str = DEFAULT_LOCALE,
        fixed: str = DEFAULT_LOCALE,
        cookie: str = LOCALE_COOKIE,
    ) -> LocalePolicy:
        available: dict[str, None] = {}
        labels: dict[str, str] = {}
        rtl: set[str] = set(RTL_LOCALES)
        for directory in directories:
            root = Path(directory)
            if not root.is_dir():
                continue
            for language in sorted(root.iterdir()):
                catalogue = language / "LC_MESSAGES" / "messages.po"
                if not catalogue.is_file():
                    continue
                tag = LocalePolicy.canonical(language.name) or language.name
                available[tag] = None
                meta = language / "locale.json"
                if meta.is_file():
                    import json

                    data = json.loads(meta.read_text(encoding="utf-8"))
                    if data.get("name"):
                        labels[tag] = str(data["name"])
                    if str(data.get("direction", "")).lower() == "rtl":
                        rtl.add(tag.lower())
        default_tag = LocalePolicy.canonical(default) or DEFAULT_LOCALE
        fixed_tag = LocalePolicy.canonical(fixed) or default_tag
        available[default_tag] = None
        if fixed_tag:
            available[fixed_tag] = None
        return LocalePolicy(
            mode=FIXED if str(mode).strip().lower() == FIXED else AUTO,
            default=default_tag,
            fixed=fixed_tag,
            available=frozenset(available),
            rtl=frozenset(rtl),
            labels=labels,
            cookie=cookie,
        )

    @classmethod
    def policy(cls, settings: object | None = None) -> LocalePolicy:
        """Packaged catalogues first, then any extra directories."""
        extras = [
            part.strip()
            for part in str(getattr(settings, "locales_extra", "")).split(",")
            if part.strip()
        ]
        return cls.discover(
            [LOCALES_DIR, *extras],
            mode=str(getattr(settings, "locale_mode", AUTO)),
            default=DEFAULT_LOCALE,
            fixed=str(getattr(settings, "locale", DEFAULT_LOCALE)),
        )


def normalize_locale(value: str | None) -> str | None:
    """Map a BCP 47-ish tag onto one of the shipped locales, or ``None``."""
    matched = Locales.policy().match(value)
    return matched.replace("-", "_") if matched else None


def text_direction(locale: str | None) -> str:
    """The ``dir`` attribute matching a catalogue name or a tag."""
    return Locales.policy().direction(locale)


def locale_tag(locale: str) -> str:
    """The wire/profile form of an internal catalogue name."""
    return "zh-CN" if locale == "zh_CN" else locale


def preferred_locale(header: str | None) -> str | None:
    """The best supported locale named by ``Accept-Language``."""
    policy = Locales.policy()
    for tag in policy.order(header):
        matched = policy.match(tag)
        if matched is not None:
            return matched.replace("-", "_")
    return None


def resolve_locale(cookie: str | None, accept_language: str | None) -> str:
    """Cookie wins, then the browser's preference list, then English."""
    return (
        normalize_locale(cookie) or preferred_locale(accept_language) or DEFAULT_LOCALE
    )


@lru_cache(maxsize=len(SUPPORTED_LOCALES))
def translations(locale: str) -> gettext.NullTranslations:
    """Load one locale from its ``.po`` catalog; English needs no catalog.

    Babel is imported here rather than at module scope: it belongs to the
    optional web stack, while identity-only consumers import this module (via
    preferences) without ever asking for a translation.
    """
    if locale == DEFAULT_LOCALE:
        return gettext.NullTranslations()
    path = LOCALES_DIR / locale / "LC_MESSAGES" / "messages.po"
    if not path.is_file():
        return gettext.NullTranslations()
    from babel.messages.mofile import write_mo
    from babel.messages.pofile import read_po

    with path.open("rb") as stream:
        catalog = read_po(stream)
    buffer = BytesIO()
    write_mo(buffer, catalog)
    buffer.seek(0)
    return gettext.GNUTranslations(buffer)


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
