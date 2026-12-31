# tests/rhosocial/activerecord_test/rbac/test_rbac_provider_contract.py
"""Contract-shape tests for RBACProviderBase / AsyncRBACProviderBase."""

from rhosocial.activerecord.model import ActiveRecord
from provider_contract import RBACProviderBase, AsyncRBACProviderBase


class _SQLiteProvider(RBACProviderBase):
    """Minimal SQLite provider demonstrating the contract (sync side)."""

    def get_test_scenarios(self):
        return ["memory"]

    def setup_rbac_models(self):
        from rhosocial.user.models.identity.models import User
        from rhosocial.user_app.profile import UserInfo
        from rhosocial.user.models.rbac.models import (
            Role, Permission, UserRole, RolePermission,
        )
        from rhosocial.activerecord.backend.impl.sqlite.backend import (
            SQLiteBackend,
        )
        from rhosocial.activerecord.backend.impl.sqlite.config import (
            SQLiteConnectionConfig,
        )
        from rhosocial.user.models.impl.postgres.schema import create_all

        config = SQLiteConnectionConfig(database=":memory:")
        User.configure(config, SQLiteBackend)
        backend = User.backend()
        models = [UserInfo, Role, Permission, UserRole, RolePermission]
        for m in models:
            m.__backend__ = backend
        create_all(backend)
        return [User] + models

    def cleanup_after_test(self):
        from rhosocial.user.models.identity.models import User
        from rhosocial.user_app.profile import UserInfo
        from rhosocial.user.models.rbac.models import (
            Role, Permission, UserRole, RolePermission,
        )
        for m in (User, UserInfo, Role, Permission, UserRole,
                  RolePermission):
            m.__backend__ = None


class TestProviderContract:
    def test_contract_is_abstract(self):
        import pytest
        with pytest.raises(TypeError):
            RBACProviderBase()

    def test_async_contract_is_abstract(self):
        import pytest
        with pytest.raises(TypeError):
            AsyncRBACProviderBase()

    def test_sqlite_provider_satisfies_sync_contract(self, sync_db):
        provider = _SQLiteProvider()
        assert isinstance(provider, RBACProviderBase)
        models = provider.setup_rbac_models()
        assert all(issubclass(m, ActiveRecord) for m in models)
        assert len(models) == 6
        provider.cleanup_after_test()
