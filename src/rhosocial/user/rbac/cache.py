# src/rhosocial/user/rbac/cache.py
"""Lightweight TTL cache for RBAC decision results.

Keys are (user_id, action, resource, instance, attrs) tuples. A short TTL
keeps decisions fresh while avoiding repeated DB round-trips within a
request. `invalidate(user_id)` drops all entries for a user (call after
role/permission mutations).
"""

import time
from typing import Any, Dict, Optional, Tuple


class TTLCache:
    """In-memory TTL cache. Not thread-safe by design; the async checker uses
    a single event loop. For multi-process deployments, wrap or replace with a
    shared store (the interface stays the same)."""

    def __init__(self, ttl_seconds: float = 60.0) -> None:
        self._ttl = ttl_seconds
        self._store: Dict[Any, Tuple[bool, float]] = {}

    def get(self, key: Any) -> Optional[bool]:
        entry = self._store.get(key)
        if entry is None:
            return None
        value, expires_at = entry
        if time.monotonic() > expires_at:
            self._store.pop(key, None)
            return None
        return value

    def set(self, key: Any, value: bool) -> None:
        self._store[key] = (value, time.monotonic() + self._ttl)

    def invalidate(self, user_id: int) -> None:
        """Drop all decisions for a given user."""
        self._store = {k: v for k, v in self._store.items() if k[0] != user_id}

    def clear(self) -> None:
        self._store.clear()
