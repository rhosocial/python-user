# tests/user_app/test_rest.py
"""REST shell tests: the FastAPI adapter over the same ActionSpecs."""

import httpx
import pytest
from fastapi import FastAPI

from rhosocial.user_app.app import API_PREFIX


@pytest.fixture
async def rest_client(application):
    app = FastAPI()
    application.mount_rest(app, probes=False)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def test_missing_bearer_is_401(rest_client, seeded):
    response = await rest_client.get(f"{API_PREFIX}/users")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


async def test_unknown_bearer_is_401(rest_client, seeded):
    response = await rest_client.get(f"{API_PREFIX}/users", headers=_auth("not-the-operator-key"))
    assert response.status_code == 401


async def test_list_users(rest_client, seeded, operator_token):
    response = await rest_client.get(f"{API_PREFIX}/users", headers=_auth(operator_token))
    assert response.status_code == 200
    body = response.json()
    assert [row["username"] for row in body["data"]] == ["alice"]


async def test_get_user(rest_client, seeded, operator_token):
    response = await rest_client.get(
        f"{API_PREFIX}/users/{seeded['user_id']}", headers=_auth(operator_token)
    )
    assert response.status_code == 200
    assert response.json()["data"]["id"] == seeded["user_id"]


async def test_create_group(rest_client, seeded, operator_token):
    response = await rest_client.post(
        f"{API_PREFIX}/groups",
        json={"name": "platform"},
        headers=_auth(operator_token),
    )
    assert response.status_code == 200
    assert response.json()["data"]["name"] == "platform"


async def test_assign_role(rest_client, seeded, operator_token):
    response = await rest_client.post(
        f"{API_PREFIX}/roles/assign",
        json={"user_id": seeded["user_id"], "role_id": seeded["role_id"]},
        headers=_auth(operator_token),
    )
    assert response.status_code == 200
    assert response.json()["data"]["created"] == 1


async def test_create_group_rejects_unknown_field(rest_client, seeded, operator_token):
    response = await rest_client.post(
        f"{API_PREFIX}/groups",
        json={"name": "platform", "unknown": "x"},
        headers=_auth(operator_token),
    )
    assert response.status_code == 422
