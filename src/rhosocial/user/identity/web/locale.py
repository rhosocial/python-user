# src/rhosocial/user/identity/web/locale.py
"""The six languages this surface's own strings are shipped in.

The host application negotiates its page language however it likes and leaves
the answer in ``request.state.locale``.  This object only maps *any* tag onto
one of the catalogues the surface actually carries, so the login form speaks a
language the reader understands even when the host has more (or fewer) locales
than the six the login strings ship in.

The mapping is explicit, not fuzzy: Chinese tags of any script become
``zh_CN`` (modern standard Chinese is the only Chinese catalogue delivered),
close languages fall back through a fixed table, and everything else uses
English.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

#: English is the source language; the other five ship catalogues.
DEFAULT_LOCALE = "en"

SUPPORTED_LOCALES = ("en", "zh_CN", "ar", "fr", "ru", "es")

#: Right-to-left languages; the host's base template flips the document.
RTL_LOCALES = frozenset({"ar"})

#: Tags close enough to a shipped language to use its catalogue.
NEAR_LOCALES = {
    "pt": "es",
    "gl": "es",
    "ca": "es",
    "uk": "ru",
    "be": "ru",
    "fa": "ar",
    "ur": "ar",
}


@dataclass(frozen=True)
class LocalLoginLocale:
    """Language negotiation for the login surface's own strings.

    ``cookie_name`` is the reader's remembered choice; the surface never writes
    it (the host's switcher owns that), it only reads it when the host has not
    already decided.
    """

    cookie_name: str
    default: str = DEFAULT_LOCALE

    @classmethod
    def all_chinese_as_simplified(cls, tag: str) -> Optional[str]:
        """``zh``, ``zh-CN``, ``zh-TW``, ``zh-Hans`` -> ``zh_CN`` (and so on)."""
        primary = tag.replace("_", "-").split("-", 1)[0].lower()
        return "zh_CN" if primary == "zh" else None

    @classmethod
    def match(cls, tag: Optional[str]) -> Optional[str]:
        """The shipped catalogue *tag* names, or ``None``."""
        if not tag:
            return None
        cleaned = tag.strip().replace("_", "-")
        if not cleaned:
            return None
        simplified = cls.all_chinese_as_simplified(cleaned)
        if simplified is not None:
            return simplified
        primary = cleaned.split("-", 1)[0].lower()
        if primary in SUPPORTED_LOCALES:
            return primary
        return NEAR_LOCALES.get(primary)

    @classmethod
    def direction(cls, locale: Optional[str]) -> str:
        """``rtl`` for Arabic, ``ltr`` otherwise."""
        matched = cls.match(locale) or DEFAULT_LOCALE
        return "rtl" if matched in RTL_LOCALES else "ltr"

    def resolve(self, cookie: Optional[str], accept_language: Optional[str]) -> str:
        """Explicit choice first, then the browser's list, then English."""
        return (
            self.match(cookie)
            or self._preferred(accept_language)
            or self.match(self.default)
            or DEFAULT_LOCALE
        )

    def _preferred(self, header: Optional[str]) -> Optional[str]:
        """The best supported catalogue in an ``Accept-Language`` list."""
        if not header:
            return None
        candidates: list[tuple[float, int, str]] = []
        for index, raw in enumerate(header.split(",")):
            tag = raw.strip().split(";", 1)[0]
            matched = self.match(tag)
            if matched is None:
                continue
            quality = self._quality(raw)
            if quality > 0:
                candidates.append((quality, index, matched))
        if not candidates:
            return None
        candidates.sort(key=lambda item: (-item[0], item[1]))
        return candidates[0][2]

    @staticmethod
    def _quality(part: str) -> float:
        for parameter in part.split(";")[1:]:
            key, _, value = parameter.strip().partition("=")
            if key.lower() != "q":
                continue
            try:
                return float(value)
            except ValueError:
                return 0.0
        return 1.0
