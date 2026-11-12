# src/rhosocial/user/events.py
"""Leaf event bus — the single emission point for identity/RBAC changes
(audit table and webhook/SIEM outlets are consumers of one stream; events
are async reactions, never blocking auth decision paths).

Zero internal dependencies. Capability modules call ``emit`` / ``emit_async``
unconditionally — with no subscribers this is a no-op, so adopting the audit
domain later never requires touching emitters.
"""

import asyncio
from typing import Callable, Dict, List

_SYNC: Dict[str, List[Callable]] = {}
_ASYNC: Dict[str, List[Callable]] = {}


def subscribe(event: str, handler: Callable) -> Callable:
    """Register *handler* for *event*; returns an unsubscribe callable."""
    _SYNC.setdefault(event, []).append(handler)

    def unsubscribe():
        try:
            _SYNC[event].remove(handler)
        except ValueError:
            pass
    return unsubscribe


def subscribe_async(event: str, handler: Callable) -> Callable:
    """Register a coroutine handler for *event* (consumed by emit_async)."""
    _ASYNC.setdefault(event, []).append(handler)

    def unsubscribe():
        try:
            _ASYNC[event].remove(handler)
        except ValueError:
            pass
    return unsubscribe


def emit(event: str, **payload) -> None:
    """Fire *event* synchronously to all sync subscribers.

    Subscriber exceptions are swallowed by design: telemetry must never
    break the operation that produced it.
    """
    handlers = list(_SYNC.get(event, ())) + list(_SYNC.get("*", ()))
    for handler in handlers:
        try:
            handler(event=event, **payload)
        except Exception:  # noqa: S110 - deliberate fail-open
            pass


async def emit_async(event: str, **payload) -> None:
    """Fire *event* to async subscribers (awaited sequentially)."""
    handlers = list(_ASYNC.get(event, ())) + list(_ASYNC.get("*", ()))
    for handler in handlers:
        try:
            result = handler(event=event, **payload)
            if asyncio.iscoroutine(result):
                await result
        except Exception:  # noqa: S110 - deliberate fail-open
            pass


def clear() -> None:
    """Test helper: drop all subscriptions."""
    _SYNC.clear()
    _ASYNC.clear()
