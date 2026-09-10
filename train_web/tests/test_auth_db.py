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


# NOTE: '첫 가입자 = admin' 규칙은 라우터(추후 태스크)에서 구현된다.
# 아래 테스트는 database.create_user가 주어진 role/status를 그대로 저장하는지만 검증하며,
# _register()가 라우터의 로직을 흉내낸다. 라우터 복원 시 실제 커버리지는 test_api.py가 담당.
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


def test_create_user_stores_admin_role_and_approved_status():
    created = asyncio.run(_register("james", "pw1234", "제임스"))
    user = asyncio.run(database.get_user_by_username("james"))
    assert user["id"] == created["id"]
    assert user["role"] == "admin"
    assert user["status"] == "approved"


def test_create_user_stores_pending_status():
    asyncio.run(_register("a", "x", "A"))
    asyncio.run(_register("b", "x", "B"))
    user = asyncio.run(database.get_user_by_username("b"))
    assert user["role"] == "user"
    assert user["status"] == "pending"


def test_password_and_jwt_roundtrip():
    h = jwt_auth.hash_password("secret")
    assert jwt_auth.verify_password("secret", h)
    assert not jwt_auth.verify_password("wrong", h)
    token = jwt_auth.create_access_token(42, "", "user")
    payload = jwt_auth.decode_token(token)
    assert int(payload["sub"]) == 42


def test_crypto_roundtrip():
    enc = crypto.encrypt_value("카드번호1234")
    assert enc != "카드번호1234"
    assert crypto.decrypt_value(enc) == "카드번호1234"


# ---------------------------------------------------------------------------
# 2026-09 고속철도 통합 마이그레이션 (database._migrate_srt_to_ktx).
# - ("SRT","options")는 원래 KTX 전용 옵션이 잘못 저장돼 있던 것 -> KTX로 이동
# - 나머지 SRT 행(암호화된 계정정보 포함)은 삭제
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_srt_settings_are_migrated_and_purged():
    import aiosqlite
    from app.config import DB_PATH

    await database.set_setting("SRT", "id", "srt-user", user_id=1)
    await database.set_setting("SRT", "pass", "srt-pw", user_id=1)
    await database.set_setting("SRT", "ok", "1", user_id=1)
    await database.set_setting("SRT", "station", "수서,부산", user_id=1)
    await database.set_setting("SRT", "options", "child,ktx", user_id=1)

    await database.init_db()  # 마이그레이션 재실행

    assert await database.get_setting("KTX", "options", user_id=1) == "child,ktx"
    for key in ("id", "pass", "ok", "station", "options"):
        assert await database.get_setting("SRT", key, user_id=1) is None

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM settings WHERE category = 'SRT'")
        assert (await cursor.fetchone())[0] == 0


@pytest.mark.asyncio
async def test_existing_ktx_options_win_over_srt_row():
    """이미 KTX 쪽에 값이 있으면 SRT 행이 덮어쓰지 않고 그냥 삭제돼야 한다."""
    await database.set_setting("KTX", "options", "senior", user_id=1)
    await database.set_setting("SRT", "options", "child", user_id=1)

    await database.init_db()

    assert await database.get_setting("KTX", "options", user_id=1) == "senior"
    assert await database.get_setting("SRT", "options", user_id=1) is None


@pytest.mark.asyncio
async def test_migration_is_idempotent_and_keeps_ktx_credentials():
    await database.set_setting("KTX", "id", "ktx-user", user_id=1)
    await database.set_setting("KTX", "pass", "ktx-pw", user_id=1)
    await database.set_setting("SRT", "id", "srt-user", user_id=1)

    await database.init_db()
    await database.init_db()

    assert await database.get_setting("KTX", "id", user_id=1) == "ktx-user"
    assert await database.get_setting("KTX", "pass", user_id=1) == "ktx-pw"
    assert await database.get_setting("SRT", "id", user_id=1) is None
