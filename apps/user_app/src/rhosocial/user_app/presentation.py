# apps/user_app/src/rhosocial/user_app/presentation.py
"""Presentation-only formatting of canonical values.

The backend stores and returns UTC instants; this module turns them into text
for the active locale. It never changes the value itself.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from babel.dates import format_datetime as babel_format_datetime


def format_datetime_value(value: Any, *, locale: str, format: str = "medium") -> str:
    """Render one canonical UTC instant for ``locale``."""
    if value is None:
        return "—"
    if isinstance(value, (int, float)):
        value = datetime.fromtimestamp(value, tz=timezone.utc)
    if isinstance(value, str):
        text = value[:-1] + "+00:00" if value.endswith("Z") else value
        value = datetime.fromisoformat(text)
    if not isinstance(value, datetime):
        return str(value)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return babel_format_datetime(
        value, format=format, locale=locale, tzinfo=timezone.utc
    )


__all__ = ["format_datetime_value"]
