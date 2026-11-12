# tests/rhosocial/activerecord_test/rbac/provider_contract.py
"""RBACProviderBase — the backend-agnostic contract for RBAC test providers.

This mirrors the testsuite's provider pattern (see
python-activerecord-testsuite/.../feature/relation/interfaces.py). Each future
backend (MySQL / PostgreSQL / ...) implements this interface so the same RBAC
test logic runs unchanged against that backend. Wiring it into the shared
testsuite registry is a follow-up; the contract lives here first so the RBAC
package stays self-contained and SQLite-verifiable today.
"""

from abc import ABC, abstractmethod
from typing import List, Type

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord


class RBACProviderBase(ABC):
    """Contract every RBAC backend provider must fulfil (sync side)."""

    @abstractmethod
    def setup_rbac_models(self) -> List[Type[ActiveRecord]]:
        """Configure all sync RBAC models against a live backend, create the
        schema, and return the configured model classes."""

    @abstractmethod
    def cleanup_after_test(self) -> None:
        """Drop schema / disconnect backends / delete temp files."""

    @abstractmethod
    def get_test_scenarios(self) -> List[str]:
        """Return scenario names (e.g. ["memory", "file"]) for parametrization."""


class AsyncRBACProviderBase(ABC):
    """Async mirror of RBACProviderBase (same method names)."""

    @abstractmethod
    async def setup_rbac_models(self) -> List[Type[AsyncActiveRecord]]:
        """Configure all async RBAC models against a live backend."""

    @abstractmethod
    async def cleanup_after_test(self) -> None:
        """Teardown (awaitable)."""

    @abstractmethod
    def get_test_scenarios(self) -> List[str]:
        """Return scenario names for parametrization."""
