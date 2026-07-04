import os

os.environ["SRTGO_DB_PATH"] = "/tmp/train_api_test.db"
os.environ.setdefault("SRTGO_SECRET_KEY", "a" * 64)
os.environ.setdefault("SRTGO_JWT_SECRET", "b" * 64)

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.server import make_app


@pytest_asyncio.fixture
async def client():
    if os.path.exists("/tmp/train_api_test.db"):
        os.remove("/tmp/train_api_test.db")
    app = make_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        # startup 이벤트 수동 트리거 (lifespan)
        async with app.router.lifespan_context(app):
            yield c


@pytest.mark.asyncio
async def test_health(client):
    r = await client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_register_login_me_flow(client):
    r = await client.post(
        "/api/user/register",
        json={"username": "james", "password": "pw123456", "nickname": "J"},
    )
    assert r.status_code == 200
    body = r.json()
    # First registered user is auto-approved admin and gets a token immediately.
    assert body["status"] == "approved"
    assert body["user"]["role"] == "admin"

    r = await client.post(
        "/api/user/login",
        json={"username": "james", "password": "pw123456"},
    )
    assert r.status_code == 200
    token = r.json()["token"]

    r = await client.get("/api/user/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["role"] == "admin"
    assert r.json()["username"] == "james"


@pytest.mark.asyncio
async def test_second_user_is_pending_and_cannot_login(client):
    await client.post(
        "/api/user/register",
        json={"username": "admin1", "password": "pw123456", "nickname": "A"},
    )
    r = await client.post(
        "/api/user/register",
        json={"username": "second", "password": "pw123456", "nickname": "S"},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "pending"

    r = await client.post(
        "/api/user/login",
        json={"username": "second", "password": "pw123456"},
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_protected_route_rejects_anonymous(client):
    r = await client.get("/api/settings/telegram")
    assert r.status_code in (401, 403)


@pytest.mark.asyncio
async def test_public_routes_do_not_require_auth(client):
    r = await client.get("/api/trains/stations")
    assert r.status_code == 200
