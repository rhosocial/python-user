# src/rhosocial/user/settings.py
"""The settings provider interface this library accepts.

The library reads no environment of its own: a deployment hands it values.
A provider is anything that can answer ``values()`` -- the environment, a
file, a database table, or a layer of several. It is a structural protocol on
purpose: an implementation written for another framework's provider satisfies
it without importing this module, as long as the shape agrees.

The shape is deliberately one synchronous method: loading may be asynchronous
(a database read), but by the time a provider is passed around it is frozen,
so consumers only ever read.
"""

from __future__ import annotations

from typing import Any, Mapping, Protocol


class SettingsProvider(Protocol):
    """A frozen source of configuration values, keyed by setting name."""

    def values(self) -> Mapping[str, Any]:
        """Every configured value; a missing key means "use the default"."""
        ...
