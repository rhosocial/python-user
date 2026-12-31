# tests/rbac/test_identity_token.py
"""Opaque local tokens: mint, verify, expiry, revocation, account status.

The token is a credential for the MCP/REST surfaces of a standalone
deployment.  Only its digest is stored; every verification re-reads the row
*and* the account, so a revoked token or a disabled account stops working
immediately rather than when a cache expires.
"""

from datetime import datetime, timedelta, timezone

import pytest

from rhosocial.user.models.identity.models import User
from rhosocial.user.identity.session import (
    AsyncUserAccountSource,
    UserAccountSource,
    LocalSessionCodec,
)
from rhosocial.user.models.identity.token import (
    LocalScopes,
    LocalToken,
    LocalTokenDigest,
    LocalTokenExpiry,
    LocalTokenIssuer,
    LocalTokenPrincipal,
    LocalTokenVerifier,
    AsyncLocalToken,
    AsyncLocalTokenIssuer,
    AsyncLocalTokenVerifier,
)
from rhosocial.user.models.impl.postgres.schema import sources_by_domain
from rhosocial.user_app.profile import AsyncUserInfo, UserInfo

from helpers import make_user, make_user_async

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


class TestTable:
    def test_the_table_is_a_registered_identity_source(self):
        assert "local_tokens" in sources_by_domain()["identity"]

    def test_the_migration_group_creates_it_with_the_other_tables(self):
        from rhosocial.user.models.impl.postgres.migration import IdentityTables

        assert "local_tokens" in IdentityTables().tables()

    def test_the_named_query_renders_the_declared_shape(self):
        from rhosocial.activerecord.backend.impl.sqlite.backend import SQLiteBackend
        from rhosocial.activerecord.backend.impl.sqlite.config import SQLiteConnectionConfig
        from rhosocial.activerecord.backend.named_expression import resolve_named_expression
        from rhosocial.user.models.impl.postgres.schema import NamedStatements

        backend = SQLiteBackend(SQLiteConnectionConfig(database=":memory:"))
        sql = resolve_named_expression(
            NamedStatements.CREATE_TABLE, backend.dialect, {"table": "local_tokens"}
        ).to_sql()[0]

        assert "local_tokens" in sql
        assert "token_hash" in sql and "revoked_at" in sql
        assert "uq_local_token_hash" in sql
        assert "users" in sql  # the foreign key is in the statement, not a repair

    def test_the_declared_shape_is_the_documented_one(self):
        assert {"user_id", "token_hash", "scopes", "expires_at", "revoked_at"} <= set(
            LocalToken.model_fields
        )
        assert LocalToken.__foreign_keys__["user_id"] == ("users", "id", "cascade")

    def test_the_scope_wire_form_round_trips(self):
        assert LocalScopes.join(["b", "a", "a"]) == "a b"
        assert LocalScopes.split("a b") == frozenset({"a", "b"})
        assert LocalScopes.from_csv("a, b") == ("a", "b")


class TestIssue:
    def test_only_the_digest_is_stored(self, sync_db):
        user = make_user("alice")
        issued = LocalTokenIssuer.issue(user.id, ["user.self:read"])

        row = LocalToken.find_one(issued.token_id)
        assert row is not None
        assert row.token_hash == LocalTokenDigest.of(issued.token)
        assert row.token_hash != issued.token
        stored = {value for value in row.__dict__.values() if isinstance(value, str)}
        assert issued.token not in stored

    def test_the_summary_does_not_reveal_the_token(self, sync_db):
        user = make_user("alice")
        issued = LocalTokenIssuer.issue(user.id, ["user.self:read"])
        assert issued.token not in issued.describe()

    def test_scopes_are_normalised(self, sync_db):
        user = make_user("alice")
        issued = LocalTokenIssuer.issue(user.id, ["b.scope:read", "a.scope:read"])
        assert issued.scopes == frozenset({"a.scope:read", "b.scope:read"})
        assert LocalToken.find_one(issued.token_id).scopes == "a.scope:read b.scope:read"

    def test_two_issues_produce_different_tokens(self, sync_db):
        user = make_user("alice")
        first = LocalTokenIssuer.issue(user.id, ["user.self:read"])
        second = LocalTokenIssuer.issue(user.id, ["user.self:read"])
        assert first.token != second.token
        assert first.token_id != second.token_id


class TestVerify:
    def test_a_valid_token_returns_its_owner_and_scopes(self, sync_db):
        user = make_user("alice")
        issued = LocalTokenIssuer.issue(user.id, ["ghat.runs:read", "user.self:read"])
        verifier = LocalTokenVerifier(UserAccountSource(status_model=UserInfo))

        principal = verifier.verify(issued.token)
        assert isinstance(principal, LocalTokenPrincipal)
        assert principal.subject == str(user.id)
        assert principal.central_user_id == str(user.id)
        assert principal.scopes == frozenset({"ghat.runs:read", "user.self:read"})
        assert principal.has_scope("ghat.runs:read")
        assert principal.token_id == str(issued.token_id)
        assert principal.client_id == "self"
        assert principal.expires_at is None

    def test_an_unknown_token_is_refused(self, sync_db):
        user = make_user("alice")
        LocalTokenIssuer.issue(user.id, ["user.self:read"])
        verifier = LocalTokenVerifier(UserAccountSource(status_model=UserInfo))
        assert verifier.verify("not-a-token") is None
        assert verifier.verify("") is None

    def test_a_token_whose_account_is_gone_is_refused(self, sync_db):
        user = make_user("alice")
        issued = LocalTokenIssuer.issue(user.id, ["user.self:read"])
        verifier = LocalTokenVerifier(UserAccountSource(status_model=UserInfo))
        assert verifier.verify(issued.token) is not None

        user.delete()
        assert verifier.verify(issued.token) is None

    def test_a_disabled_account_refuses_its_tokens(self, sync_db):
        user = make_user("alice")
        issued = LocalTokenIssuer.issue(user.id, ["user.self:read"])
        info = UserInfo.query().where(UserInfo.c.user_id == user.id).all()[0]
        info.status = "disabled"
        info.save()

        verifier = LocalTokenVerifier(UserAccountSource(status_model=UserInfo))
        assert verifier.verify(issued.token) is None

    def test_a_profile_less_account_refuses_its_tokens(self, sync_db):
        """Profiles are required by default: no row means no usable account."""
        user = User()
        user.save()
        issued = LocalTokenIssuer.issue(user.id, ["user.self:read"])

        verifier = LocalTokenVerifier(UserAccountSource(status_model=UserInfo))
        assert verifier.verify(issued.token) is None

        opted_out = LocalTokenVerifier(
            UserAccountSource(status_model=UserInfo, require_profile=False)
        )
        assert opted_out.verify(issued.token) is not None

    def test_verify_token_answers_the_sdk_shape(self, sync_db):
        user = make_user("alice")
        issued = LocalTokenIssuer.issue(user.id, ["b:read", "a:read"])
        verifier = LocalTokenVerifier(UserAccountSource(status_model=UserInfo))

        access = verifier.verify_token(issued.token)
        assert access is not None
        assert access.subject == str(user.id)
        assert access.scopes == ["a:read", "b:read"]
        assert access.token == issued.token
        assert access.expires_at is None
        assert verifier.verify_token("nope") is None

    def test_metadata_advertises_no_authorization_server(self):
        assert LocalTokenVerifier(
            UserAccountSource(require_profile=False)
        ).metadata() is None


class TestExpiry:
    def test_a_past_expiry_is_refused(self, sync_db):
        user = make_user("alice")
        issued = LocalTokenIssuer.issue(
            user.id, ["user.self:read"], expires_at=NOW - timedelta(minutes=1)
        )
        verifier = LocalTokenVerifier(UserAccountSource(status_model=UserInfo))
        assert verifier.verify(issued.token, now=NOW) is None

    def test_a_future_expiry_is_accepted_until_it_passes(self, sync_db):
        user = make_user("alice")
        issued = LocalTokenIssuer.issue(
            user.id, ["user.self:read"], expires_at=NOW + timedelta(hours=1)
        )
        verifier = LocalTokenVerifier(UserAccountSource(status_model=UserInfo))
        assert verifier.verify(issued.token, now=NOW) is not None
        assert verifier.verify(issued.token, now=NOW + timedelta(hours=2)) is None

    def test_the_principal_carries_the_epoch_expiry(self, sync_db):
        user = make_user("alice")
        issued = LocalTokenIssuer.issue(
            user.id, ["user.self:read"], expires_at=NOW + timedelta(hours=1)
        )
        principal = LocalTokenVerifier(
            UserAccountSource(status_model=UserInfo)
        ).verify(issued.token, now=NOW)
        assert principal is not None
        assert principal.expires_at == int(issued.expires_at.timestamp())

    @pytest.mark.parametrize(
        ("text", "minutes"),
        [("30m", 30), ("12h", 720), ("7d", 10080)],
    )
    def test_durations_are_relative_to_now(self, text, minutes):
        assert LocalTokenExpiry.parse(text, now=NOW) == NOW + timedelta(minutes=minutes)

    def test_an_iso_instant_is_absolute(self):
        assert LocalTokenExpiry.parse("2026-06-01T00:00:00", now=NOW) == datetime(
            2026, 6, 1, tzinfo=timezone.utc
        )

    def test_an_unparseable_value_is_a_usage_error(self):
        with pytest.raises(ValueError):
            LocalTokenExpiry.parse("soon")

    def test_empty_means_no_expiry(self):
        assert LocalTokenExpiry.parse("") is None
        assert LocalTokenExpiry.parse(None) is None


class TestRevoke:
    def test_revoking_by_id_refuses_the_token(self, sync_db):
        user = make_user("alice")
        issued = LocalTokenIssuer.issue(user.id, ["user.self:read"])
        verifier = LocalTokenVerifier(UserAccountSource(status_model=UserInfo))
        assert verifier.verify(issued.token) is not None

        assert LocalTokenIssuer.revoke(issued.token_id) == 1
        row = LocalToken.find_one(issued.token_id)
        assert row.revoked_at is not None
        assert verifier.verify(issued.token) is None

    def test_revoking_by_the_raw_token_works(self, sync_db):
        user = make_user("alice")
        issued = LocalTokenIssuer.issue(user.id, ["user.self:read"])
        assert LocalTokenIssuer.revoke(token=issued.token) == 1

    def test_revoking_an_unknown_value_changes_nothing(self, sync_db):
        make_user("alice")
        assert LocalTokenIssuer.revoke(token="nope") == 0
        assert LocalTokenIssuer.revoke(99999) == 0

    def test_revoke_without_an_identifier_is_a_usage_error(self, sync_db):
        with pytest.raises(ValueError):
            LocalTokenIssuer.revoke()

    def test_revocation_is_a_write_not_a_delete(self, sync_db):
        user = make_user("alice")
        issued = LocalTokenIssuer.issue(user.id, ["user.self:read"])
        LocalTokenIssuer.revoke(issued.token_id)
        assert LocalToken.find_one(issued.token_id) is not None


class TestResource:
    """The deployment's resource identifier travels with the verification."""

    RESOURCE = "https://crm.example/mcp"

    def test_the_principal_and_the_sdk_token_carry_it(self, sync_db):
        user = make_user("alice")
        issued = LocalTokenIssuer.issue(user.id, ["user.self:read"])
        verifier = LocalTokenVerifier(
            UserAccountSource(status_model=UserInfo), resource=self.RESOURCE
        )

        principal = verifier.verify(issued.token)
        assert principal is not None and principal.resource == self.RESOURCE
        access = verifier.verify_token(issued.token)
        assert access is not None and access.resource == self.RESOURCE
        assert verifier.resource == self.RESOURCE

    def test_no_resource_keeps_the_previous_empty_answer(self, sync_db):
        user = make_user("alice")
        issued = LocalTokenIssuer.issue(user.id, ["user.self:read"])
        verifier = LocalTokenVerifier(UserAccountSource(status_model=UserInfo))
        assert verifier.verify(issued.token).resource == ""
        assert verifier.verify_token(issued.token).resource == ""

    async def test_the_async_twin_carries_it_too(self, async_db):
        user = await make_user_async("alice")
        issued = await AsyncLocalTokenIssuer.issue(user.id, ["user.self:read"])
        verifier = AsyncLocalTokenVerifier(
            AsyncUserAccountSource(status_model=AsyncUserInfo),
            resource=self.RESOURCE,
        )

        principal = await verifier.verify(issued.token)
        assert principal is not None and principal.resource == self.RESOURCE
        access = await verifier.verify_token(issued.token)
        assert access is not None and access.resource == self.RESOURCE


class TestAsyncTwin:
    CAPABILITY = "user.self:read"

    async def test_issue_verify_and_revoke(self, async_db):
        user = await make_user_async("alice")
        issued = await AsyncLocalTokenIssuer.issue(user.id, [self.CAPABILITY])

        row = await AsyncLocalToken.find_one(issued.token_id)
        assert row.token_hash == LocalTokenDigest.of(issued.token)

        verifier = AsyncLocalTokenVerifier(AsyncUserAccountSource(status_model=AsyncUserInfo))
        principal = await verifier.verify(issued.token)
        assert principal is not None and principal.subject == str(user.id)
        access = await verifier.verify_token(issued.token)
        assert access is not None and access.scopes == [self.CAPABILITY]
        assert verifier.metadata() is None

        assert await AsyncLocalTokenIssuer.revoke(token=issued.token) == 1
        assert await verifier.verify(issued.token) is None

    async def test_an_expired_token_is_refused(self, async_db):
        user = await make_user_async("alice")
        issued = await AsyncLocalTokenIssuer.issue(
            user.id, [self.CAPABILITY], expires_at=NOW - timedelta(seconds=1)
        )
        verifier = AsyncLocalTokenVerifier(AsyncUserAccountSource(status_model=AsyncUserInfo))
        assert await verifier.verify(issued.token, now=NOW) is None


class TestSessionAndTokenStayDistinct:
    """A token is not a session cookie, and neither is accepted by the other."""

    def test_a_token_is_not_a_session_cookie(self, sync_db):
        user = make_user("alice")
        issued = LocalTokenIssuer.issue(user.id, ["user.self:read"])
        assert LocalSessionCodec.decode(issued.token, "secret") is None

    def test_a_session_cookie_is_not_a_token(self, sync_db):
        user = make_user("alice")
        cookie = LocalSessionCodec.encode(
            subject=str(user.id), session_epoch=0, secret="secret", ttl_seconds=60
        )
        verifier = LocalTokenVerifier(UserAccountSource(status_model=UserInfo))
        assert verifier.verify(cookie) is None


