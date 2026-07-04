import asyncio
import os
import pytest

os.environ["SRTGO_DB_PATH"] = "/tmp/train_test.db"
os.environ.setdefault("SRTGO_SECRET_KEY", "a" * 64)
os.environ.setdefault("SRTGO_JWT_SECRET", "b" * 64)

from app import database, jwt_auth, crypto


@pytest.fixture(autouse=True)
def clean_db():
    if os.path.exists("/tmp/train_test.db"):
        os.remove("/tmp/train_test.db")
    asyncio.run(database.init_db())
    yield


async def _register(username: str, password: str, nickname: str) -> dict:
    """Mimic the legacy auth router's registration flow: the first user
    becomes an approved admin, everyone after is a pending user. This
    logic lives in routers/auth.py (not restored in this task), so the
    test reproduces it using database.count_users()."""
    is_first = (await database.count_users()) == 0
    role = "admin" if is_first else "user"
    status = "approved" if is_first else "pending"
    pw_hash = jwt_auth.hash_password(password)
    user_id = await database.create_user(username, pw_hash, nickname, role, status)
    return {"id": user_id, "role": role, "status": status}


def test_first_user_is_admin_approved():
    created = asyncio.run(_register("james", "pw1234", "제임스"))
    user = asyncio.run(database.get_user_by_username("james"))
    assert user["id"] == created["id"]
    assert user["role"] == "admin"
    assert user["status"] == "approved"


def test_second_user_is_pending():
    asyncio.run(_register("a", "x", "A"))
    asyncio.run(_register("b", "x", "B"))
    user = asyncio.run(database.get_user_by_username("b"))
    assert user["role"] == "user"
    assert user["status"] == "pending"


def test_password_and_jwt_roundtrip():
    h = jwt_auth.hash_password("secret")
    assert jwt_auth.verify_password("secret", h)
    assert not jwt_auth.verify_password("wrong", h)
    token = jwt_auth.create_access_token(42)
    payload = jwt_auth.decode_token(token)
    assert int(payload["sub"]) == 42


def test_crypto_roundtrip():
    enc = crypto.encrypt_value("카드번호1234")
    assert enc != "카드번호1234"
    assert crypto.decrypt_value(enc) == "카드번호1234"
