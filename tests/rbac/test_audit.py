# tests/rhosocial/activerecord_test/rbac/test_audit.py
"""Audit domain: event-bus persistence + append-only semantics."""
import json

import pytest

from rhosocial.user import audit  # noqa: F401 — adopt-by-import subscription
from rhosocial.user.audit import AuditLog, AsyncAuditLog
from rhosocial.user.events import clear, emit, subscribe
from rhosocial.user.models.identity.password import set_password, set_password_async

from helpers import make_user, make_user_async


@pytest.fixture(autouse=True)
def _clean_bus():
    subs = dict(subscribe.__globals__["_SYNC"]), \
        dict(subscribe.__globals__["_ASYNC"])
    yield
    clear()
    subscribe.__globals__["_SYNC"].update(
        {k: list(v) for k, v in subs[0].items()})
    subscribe.__globals__["_ASYNC"].update(
        {k: list(v) for k, v in subs[1].items()})


class TestSync:

    def test_password_rotation_writes_audit_rows(self, sync_db):
        u = make_user("u")
        set_password(u, "one")
        set_password(u, "two")

        rows = AuditLog.query().where(
            AuditLog.c.entity_type == "credential").all()
        assert len(rows) == 2
        assert {r.action for r in rows} == {"credential.rotated"}
        for r in rows:
            payload = json.loads(r.after_json)
            assert payload["user_id"] == u.id
            assert "password" not in r.after_json  # no plaintext ever

    def test_direct_record_round_trip(self, sync_db):
        row = AuditLog.record(entity_type="user", entity_id=7,
                              action="created", after={"username": "alice"},
                              actor_user_id=None)
        found = AuditLog.find_one(row.id)
        assert found.action == "created"
        assert json.loads(found.after_json)["username"] == "alice"
        assert found.occurred_at is not None

    def test_unbound_backend_is_noop(self):
        emit("credential.rotated", entity_type="ghost", entity_id="1")

    def test_subscriber_exception_fail_open(self, sync_db):
        seen = []

        def boom(**kw):
            raise RuntimeError("telemetry down")

        unsub = subscribe("custom.event", boom)
        unsub2 = subscribe("custom.event",
                           lambda **kw: seen.append(kw.get("entity_id")))
        emit("custom.event", entity_id="42")
        unsub()
        unsub2()
        assert seen == ["42"]


class TestAsync:

    @pytest.mark.asyncio
    async def test_async_rotation_writes_rows(self, async_db):
        u = await make_user_async("u")
        await set_password_async(u, "secret")

        rows = await AsyncAuditLog.query().where(
            AsyncAuditLog.c.entity_type == "credential").all()
        assert len(rows) == 1
        assert rows[0].action == "credential.rotated"

    @pytest.mark.asyncio
    async def test_emit_async_wildcard(self, async_db):
        got = []
        from rhosocial.user import events
        unsub = events.subscribe_async(
            "*", lambda **kw: got.append(kw["event"]))
        await events.emit_async("anything.here", entity_id="1")
        unsub()
        assert got == ["anything.here"]
