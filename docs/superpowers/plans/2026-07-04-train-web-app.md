# SRT/KTX Train Web App (train.james-seo.com) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** srtgo 예매 엔진(Kotlin 안드로이드 앱 로직 기준)을 우분투 서버에서 24시간 구동되는 FastAPI 단일 프로세스 + 정적 PWA 웹앱으로 만들고 `train.james-seo.com`으로 공개한다.

**Architecture:** mokdong_check_app과 동일한 구조 — `train_web/` 자체 `.venv`, FastAPI가 API와 정적 프론트를 한 프로세스에서 서빙(`uvicorn app.server:make_app --factory`, 127.0.0.1:8773), systemd 유닛 + 공용 cloudflared 터널(ingress 한 줄 추가). 예매 코어는 srtgo Python 패키지(수정 금지, import만)를 쓰되 KTX는 `KorailBypass`(신형 www.korail.com/ebizweb + RSA 로그인)로 교체 — 이것이 Kotlin 앱(`srt_android/.../core/`)과 로직 동등점이며, 파라미터 정합성은 Kotlin 소스와 diff로 검증한다. 인증은 구 web/ 백엔드(git `2f5ab41~1`에 보존)의 JWT 멀티유저 코드를 복원해 재사용한다.

**Tech Stack:** Python 3.10+(시스템 python3), FastAPI, uvicorn, aiosqlite, python-jose(JWT HS256), bcrypt(직접 사용), cryptography(Fernet), curl_cffi(Chrome TLS 위장), PyCryptodome(RSA), python-telegram-bot, vanilla JS PWA.

## Global Constraints

- `srtgo/` 패키지 절대 수정 금지 (import/상속만 허용)
- Kotlin 앱(`srt_android/app/src/main/java/com/srtgo/app/core/`)이 동작 기준 — 요청 파라미터/플로우가 Python과 다르면 Kotlin 쪽을 따라 `train_web/app/rail/` 안에서 패치
- 포트: `127.0.0.1:8773` / 도메인: `train.james-seo.com` / 터널: 기존 `bomicheck` 공용 터널에 ingress 추가
- `passlib` 사용 금지 — `bcrypt` 모듈 직접 사용
- JWT `sub`는 문자열: 발급 시 `str(user_id)`, 검증 시 `int(payload["sub"])`
- 첫 가입자 = 자동 admin(approved), 이후 가입자 = 승인 대기
- DB: `train_web/data/train.db` (SQLite), 민감값(철도 계정/카드/TG 토큰)은 Fernet 암호화 저장
- systemd에서 실행되므로 코드 내 상대경로 금지 — 모든 경로는 `config.py`의 `BASE_DIR` 기준
- 커밋은 태스크 단위로 자주; 메시지 끝에 `Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>`

## 참고 자산 (읽기 전용)

| 자산 | 위치 | 용도 |
|---|---|---|
| Kotlin 기준 로직 | `srt_android/app/src/main/java/com/srtgo/app/core/` | 파라미터 정합성 기준 |
| KorailBypass | `korail_bypass.py` (repo 루트, 1~127행) | KTX 신형 API 클래스 원본 |
| 구 web/ 백엔드 | `git show 2f5ab41~1:web/backend/<file>` | JWT/DB/매크로/라우터 복원 |
| mokdong 배포 패턴 | `/home/james/projects/Tennis_macro_mokdong/mokdong_check_app/deploy/` | systemd 유닛 참고 |
| 터널 설정 | `/home/james/.cloudflared/config.yml` | ingress 추가 대상 |

---

### Task 1: 프로젝트 스캐폴드

**Files:**
- Create: `train_web/requirements.txt`, `train_web/app/__init__.py`, `train_web/tests/__init__.py`, `train_web/.gitignore`
- Create(디렉터리): `train_web/{app,app/rail,app/routers,static,deploy,data,tests}`

**Interfaces:**
- Produces: `train_web/.venv/bin/python` (이후 모든 태스크의 인터프리터), `train_web/` 패키지 루트(이후 `cd train_web && .venv/bin/python -m pytest` 형태로 실행)

- [ ] **Step 1: 디렉터리/기본 파일 생성**

```bash
cd /home/james/projects/srtgo
mkdir -p train_web/{app/rail,app/routers,static,deploy,data,tests}
touch train_web/app/__init__.py train_web/app/rail/__init__.py \
      train_web/app/routers/__init__.py train_web/tests/__init__.py
```

`train_web/.gitignore`:
```
.venv/
data/
.env
__pycache__/
*.pyc
```

`train_web/requirements.txt`:
```
fastapi>=0.110
uvicorn[standard]>=0.29
aiosqlite>=0.20
python-jose[cryptography]>=3.3
bcrypt>=4.1
cryptography>=42
python-dotenv>=1.0
curl_cffi>=0.5
PyCryptodome>=3.19
python-telegram-bot>=20.0
websockets>=12
pytest>=8
pytest-asyncio>=0.23
httpx>=0.27
```

- [ ] **Step 2: venv 생성 + 의존성 설치 (백그라운드 실행 권장)**

```bash
cd /home/james/projects/srtgo/train_web
python3 -m venv .venv
.venv/bin/pip install -U pip
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -e /home/james/projects/srtgo   # srtgo 코어 (수정 없이 import)
```

- [ ] **Step 3: 설치 검증**

```bash
cd /home/james/projects/srtgo/train_web
.venv/bin/python -c "import fastapi, aiosqlite, jose, bcrypt, cryptography, curl_cffi, Crypto, srtgo; print('OK')"
```
Expected: `OK`

- [ ] **Step 4: Commit**

```bash
cd /home/james/projects/srtgo
git add train_web/requirements.txt train_web/.gitignore train_web/app train_web/tests
git commit -m "feat(train_web): project scaffold"
```

---

### Task 2: 구 web/ 백엔드 기반 모듈 복원 (config / models / crypto / database / jwt_auth)

**Files:**
- Create: `train_web/app/config.py`, `train_web/app/models.py`, `train_web/app/crypto.py`, `train_web/app/database.py`, `train_web/app/jwt_auth.py` (git 복원 후 적응)
- Create: `train_web/.env`
- Test: `train_web/tests/test_auth_db.py`

**Interfaces:**
- Produces:
  - `database.init_db()`, `database.create_user(username, password_hash, nickname) -> int`, `database.get_user_by_username(username)`, `database.get_setting(user_id, category, key)`, `database.set_setting(user_id, category, key, value, encrypted)` 등 (구 web과 동일 시그니처 유지)
  - `jwt_auth.hash_password(pw) -> str`, `jwt_auth.verify_password(pw, hash) -> bool`, `jwt_auth.create_access_token(user_id) -> str`, `jwt_auth.get_current_user` (FastAPI Depends), `jwt_auth.require_admin`
  - `crypto.encrypt_value(s) -> str`, `crypto.decrypt_value(s) -> str`
  - `config.BASE_DIR`, `config.DB_PATH`, `config.SECRET_KEY`, `config.JWT_SECRET`, `config.CORS_ORIGINS`

- [ ] **Step 1: git에서 원본 복원**

```bash
cd /home/james/projects/srtgo
for f in config models crypto database jwt_auth; do
  git show 2f5ab41~1:web/backend/$f.py > train_web/app/$f.py
done
```

- [ ] **Step 2: 적응 편집**

각 파일에서 다음만 수정 (로직 변경 금지):
1. import 경로: `from web.backend.` → `from app.` / `from .` 유지 시 그대로
2. `config.py`: `BASE_DIR = Path(__file__).resolve().parent.parent` (= `train_web/`), DB 기본 경로 `BASE_DIR / "data" / "train.db"`, `.env` 로드 경로 `BASE_DIR / ".env"`
3. 환경변수 프리픽스는 `SRTGO_` 그대로 유지 (코드 수정 최소화)

- [ ] **Step 3: .env 생성**

```bash
cd /home/james/projects/srtgo/train_web
python3 - <<'EOF'
import secrets
print(f"SRTGO_SECRET_KEY={secrets.token_hex(32)}")
print(f"SRTGO_JWT_SECRET={secrets.token_hex(32)}")
print("SRTGO_CORS_ORIGINS=https://train.james-seo.com")
EOF
```
출력을 `train_web/.env`로 저장. (TG 토큰은 Task 5에서 사용자 설정으로 관리 — 관리자 승인봇을 쓸 경우에만 `SRTGO_ADMIN_TG_TOKEN`/`SRTGO_ADMIN_TG_CHAT_ID` 추가)

- [ ] **Step 4: 실패하는 테스트 작성** — `train_web/tests/test_auth_db.py`

```python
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


def test_first_user_is_admin_approved():
    uid = asyncio.run(database.create_user(
        "james", jwt_auth.hash_password("pw1234"), "제임스"))
    user = asyncio.run(database.get_user_by_username("james"))
    assert user["id"] == uid
    assert user["role"] == "admin"
    assert user["status"] == "approved"


def test_second_user_is_pending():
    asyncio.run(database.create_user("a", jwt_auth.hash_password("x"), "A"))
    asyncio.run(database.create_user("b", jwt_auth.hash_password("x"), "B"))
    user = asyncio.run(database.get_user_by_username("b"))
    assert user["role"] == "user"
    assert user["status"] == "pending"


def test_password_and_jwt_roundtrip():
    h = jwt_auth.hash_password("secret")
    assert jwt_auth.verify_password("secret", h)
    assert not jwt_auth.verify_password("wrong", h)
    token = jwt_auth.create_access_token(42)
    assert jwt_auth.decode_token(token) == 42


def test_crypto_roundtrip():
    enc = crypto.encrypt_value("카드번호1234")
    assert enc != "카드번호1234"
    assert crypto.decrypt_value(enc) == "카드번호1234"
```

주의: 복원된 코드의 실제 함수명이 다르면(예: `decode_token`이 없고 `get_current_user` 내부 로직에 인라인) 테스트를 실제 시그니처에 맞추되, 없는 편의 함수는 **추가해도 된다** (복원 코드에 함수 추가는 허용, 기존 로직 변경은 금지).

- [ ] **Step 5: 테스트 실행 → 실패 확인**

```bash
cd /home/james/projects/srtgo/train_web && .venv/bin/python -m pytest tests/test_auth_db.py -v
```
Expected: import 오류 또는 FAIL (적응 편집 누락 지점이 드러남)

- [ ] **Step 6: 적응 완료 → 테스트 통과**

Run: 같은 명령. Expected: 4 passed

- [ ] **Step 7: Commit**

```bash
cd /home/james/projects/srtgo
git add train_web/app train_web/tests
git commit -m "feat(train_web): restore auth/db/crypto modules from legacy web backend"
```

---

### Task 3: KTX 바이패스 모듈 (`KorailBypass` 이식)

**Files:**
- Create: `train_web/app/rail/ktx_bypass.py`
- Test: `train_web/tests/test_ktx_bypass.py`

**Interfaces:**
- Consumes: `srtgo.ktx.Korail` (수정 금지 패키지)
- Produces: `app.rail.ktx_bypass.KorailBypass(korail_id, korail_pw, auto_login=True, verbose=False)` — `srtgo.ktx.Korail`과 동일 인터페이스(`login/search_train/reserve/reservations/tickets/pay_with_card/cancel/refund`)

- [ ] **Step 1: 클래스 이식**

repo 루트 `korail_bypass.py`의 1~127행(모듈 docstring, import, `KorailBypass` 클래스)을 그대로 `train_web/app/rail/ktx_bypass.py`로 복사. CLI 부분(`if __name__ == "__main__":` 이하)은 제외. `print(f"로그인 성공: ...")` 행은 `pass`성 로그이므로 삭제하거나 그대로 둬도 무방(서버 로그로 유용해 유지 권장).

- [ ] **Step 2: 실패하는 테스트 작성** — `train_web/tests/test_ktx_bypass.py`

```python
import srtgo.ktx as ktx
from app.rail.ktx_bypass import KorailBypass, KORAIL_MOBILE_NEW


def test_patch_endpoints_rewrites_base_url():
    KorailBypass._patch_endpoints()
    for name, url in ktx.API_ENDPOINTS.items():
        assert url.startswith(KORAIL_MOBILE_NEW), f"{name}: {url}"


def test_kotlin_parity_constants():
    # Kotlin KtxClient.kt 기준값과 동일해야 함
    assert KORAIL_MOBILE_NEW == "https://www.korail.com/ebizweb/classes/com.korail.mobile"
    k = ktx.Korail.__new__(ktx.Korail)  # __init__ 없이 클래스 기본값 확인용
    # srtgo 코어 상수 (ktx.py:517-518)
    import inspect
    src = inspect.getsource(ktx)
    assert '"AD"' in src and '"260225001"' in src
```

- [ ] **Step 3: 테스트 실행 → 실패 확인 → 이식 완료 → 통과**

```bash
cd /home/james/projects/srtgo/train_web && .venv/bin/python -m pytest tests/test_ktx_bypass.py -v
```
Expected: 최초 ModuleNotFoundError → 이식 후 2 passed

- [ ] **Step 4: Commit**

```bash
cd /home/james/projects/srtgo
git add train_web/app/rail train_web/tests/test_ktx_bypass.py
git commit -m "feat(train_web): port KorailBypass (new korail.com API + RSA login)"
```

---

### Task 4: rail_bridge 복원 + Kotlin 정합성 검증

**Files:**
- Create: `train_web/app/rail_bridge.py` (git 복원 후 적응)
- Test: `train_web/tests/test_rail_bridge.py`
- Create: `train_web/docs/kotlin-parity-checklist.md` (검증 기록)

**Interfaces:**
- Consumes: `KorailBypass`, `srtgo.srt.SRT`, `database.get_setting`, `crypto.decrypt_value`
- Produces (구 web과 동일한 브리지 API — main.py 라우터들이 사용):
  - `rail_bridge.create_rail(rail_type: str, user_id: int)` → 로그인된 SRT/Korail 클라이언트
  - `rail_bridge.search_trains(...)`, `rail_bridge.get_reservations(...)`, `rail_bridge.reserve(...)`, `rail_bridge.pay(...)`, `rail_bridge.cancel(...)` (복원 후 실제 함수명 기준으로 이 블록을 갱신해 다음 태스크에 전달)

- [ ] **Step 1: 복원 + 적응**

```bash
cd /home/james/projects/srtgo
git show 2f5ab41~1:web/backend/rail_bridge.py > train_web/app/rail_bridge.py
```
적응 편집:
1. import 경로 `web.backend.` → `app.`
2. `from srtgo.ktx import Korail` → `from app.rail.ktx_bypass import KorailBypass as Korail` (핵심 한 줄 — KTX가 신형 API로 전환됨)
3. SRT는 `from srtgo.srt import SRT` 그대로

- [ ] **Step 2: Kotlin 정합성 diff — 체크리스트 작성**

Kotlin 파일과 Python 코어를 항목별 대조해 `train_web/docs/kotlin-parity-checklist.md`에 표로 기록:

| 항목 | Kotlin 기준 | Python 확인 대상 |
|---|---|---|
| SRT login: srchDvCd 판별(이메일=2/전화=3/기타=1), deviceKey="-", auto=Y | `SrtClient.kt:57-98` | `srtgo/srt.py:700-745` |
| SRT search: dptTm1=시각앞2자리+"0000", stlbTrnClsfCd=05, trnGpCd=109, dlayTnumAplFlg=Y, netfunnelKey | `SrtClient.kt:134-155` | `srtgo/srt.py:800-830` |
| SRT search 결과 필터: stlbTrnClsfCd == "17"만 SRT | `SrtClient.kt:167` | srt.py 대응 로직 |
| SRT reserve: jobId 1101/1102, reserveType=11(개인), trnNo 5자리 0패딩, 입석대기 시 좌석등급 조정 | `SrtClient.kt:175-313` | `srtgo/srt.py:950-1010` |
| SRT standby option: psrmClChgFlg/smsSndFlg/telNo | `SrtClient.kt:315-331` | srt.py `standby_option` |
| SRT pay: athnDvCd1=J, stlMnsCd1=02, ctlDvCd=3102 등 전체 dict | `SrtClient.kt:399-456` | srt.py `pay_with_card` |
| SRT refund: reserve_info 조회 후 ogtk* 필드 사용 | `SrtClient.kt:458-495` | srt.py `refund` |
| KTX login: RSA(pblk), txtInputFlg 5/4/2, MACRO·WRC000390 즉시중단, 그 외 5회 재시도 | `KtxClient.kt:61-115` | `app/rail/ktx_bypass.py` (이미 반영) |
| KTX search: txtMenuId=11, radJobId=1, selGoTrain=109, txtSeatAttCd_4=015, 역이름 사용 | `KtxClient.kt:122-186` | `srtgo/ktx.py` `search_train` |
| KTX reserve: txtJobId 1101/1102, txtPsrmClCd 1/2, 승객별 dict | `KtxClient.kt:188-271` | ktx.py `reserve` |
| KTX pay/cancel/refund 파라미터 | `KtxClient.kt:360-434` | ktx.py 대응 메서드 |
| NetFunnel: opcode 5101/5002/5004, SRT aid=act_10 / KTX aid=act_8, 캐시 TTL 48s/50s | `NetFunnelHelper.kt` | `srtgo/srt.py`·`srtgo/ktx.py`의 NetFunnelHelper |
| Host 헤더: www.korail.com | `SessionManager.kt` | ktx_bypass `__init__` (이미 반영) |

불일치 발견 시: `srtgo/` 수정 금지이므로 `train_web/app/rail/` 안에 서브클래스/몽키패치로 Kotlin 기준으로 맞추고 체크리스트에 기록.

- [ ] **Step 3: 브리지 단위 테스트** — `train_web/tests/test_rail_bridge.py`

```python
import os
os.environ["SRTGO_DB_PATH"] = "/tmp/train_test.db"
os.environ.setdefault("SRTGO_SECRET_KEY", "a" * 64)
os.environ.setdefault("SRTGO_JWT_SECRET", "b" * 64)

from app import rail_bridge


def test_bridge_uses_bypass_for_ktx():
    import app.rail_bridge as rb
    from app.rail.ktx_bypass import KorailBypass
    # 브리지 모듈이 Korail 이름으로 KorailBypass를 바인딩했는지
    assert getattr(rb, "Korail", None) is KorailBypass


def test_bridge_uses_srt_core():
    import app.rail_bridge as rb
    from srtgo.srt import SRT
    assert getattr(rb, "SRT", None) is SRT
```
(복원된 rail_bridge의 실제 심볼 구조에 맞게 assert 대상 조정 가능 — 요지는 "KTX 경로가 반드시 KorailBypass를 통과"를 기계적으로 고정하는 것)

- [ ] **Step 4: 테스트 통과 확인 후 Commit**

```bash
cd /home/james/projects/srtgo/train_web && .venv/bin/python -m pytest tests/ -v
cd /home/james/projects/srtgo
git add train_web/app/rail_bridge.py train_web/tests train_web/docs
git commit -m "feat(train_web): rail bridge with KorailBypass + Kotlin parity checklist"
```

---

### Task 5: 매크로 엔진 + WebSocket + 텔레그램 복원

**Files:**
- Create: `train_web/app/task_manager.py`, `train_web/app/ws_manager.py`, `train_web/app/telegram_bot.py` (git 복원 후 적응)
- Test: `train_web/tests/test_task_manager.py`

**Interfaces:**
- Consumes: `rail_bridge`, `database`(macro_history), `ws_manager`
- Produces: `task_manager.start_macro(user_id, params) -> task_id(UUID str)`, `task_manager.cancel_macro(task_id)`, `task_manager.list_active(user_id)`, `ws_manager.connect/broadcast(task_id, message)`

- [ ] **Step 1: 복원 + 적응**

```bash
cd /home/james/projects/srtgo
for f in task_manager ws_manager telegram_bot; do
  git show 2f5ab41~1:web/backend/$f.py > train_web/app/$f.py
done
```
적응: import 경로 수정만. 매크로 재시도 간격이 고정 sleep이면 Kotlin/korail_bypass와 동일한 `gammavariate(4, 0.25) + 0.25`초로 맞춘다(`korail_bypass.py:149-151` 기준).

- [ ] **Step 2: 실패하는 테스트 작성** — `train_web/tests/test_task_manager.py`

```python
import asyncio
import os
import pytest

os.environ["SRTGO_DB_PATH"] = "/tmp/train_test.db"
os.environ.setdefault("SRTGO_SECRET_KEY", "a" * 64)
os.environ.setdefault("SRTGO_JWT_SECRET", "b" * 64)

from app import task_manager


class FakeRail:
    """search 3회째에 좌석 있는 열차를 돌려주는 가짜 엔진"""
    def __init__(self):
        self.calls = 0
    # 복원된 task_manager가 사용하는 실제 메서드명에 맞춰 구현
    # (search_train / reserve 시그니처는 rail_bridge 기준)


@pytest.mark.asyncio
async def test_macro_task_lifecycle(monkeypatch):
    # rail_bridge.create_rail을 FakeRail로 대체하고
    # start → list_active에 나타남 → cancel → 사라짐 을 검증
    ...
```
복원된 `task_manager.py`를 읽고 실제 시그니처로 FakeRail과 검증 로직을 완성한다 (라이프사이클: start로 UUID 반환, active 목록 포함, cancel 후 미포함, macro_history에 기록 — 이 5가지 assert는 필수).

- [ ] **Step 3: 테스트 통과 확인 후 Commit**

```bash
cd /home/james/projects/srtgo/train_web && .venv/bin/python -m pytest tests/ -v
cd /home/james/projects/srtgo && git add train_web && git commit -m "feat(train_web): macro task manager + ws + telegram"
```

---

### Task 6: 라우터 + 앱 팩토리 (`make_app`)

**Files:**
- Create: `train_web/app/routers/{auth,admin,settings,trains,reservations,macro,ws}.py` (git 복원 후 적응)
- Create: `train_web/app/server.py`
- Test: `train_web/tests/test_api.py`

**Interfaces:**
- Consumes: Task 2~5의 모든 모듈
- Produces: `app.server.make_app() -> FastAPI` — API 전체 + `/` 정적 마운트. API 경로는 구 web과 동일(`/api/user/*, /api/admin/*, /api/settings/*, /api/trains/*, /api/reservations/*, /api/macro/*, /ws/macro/{task_id}`; CLAUDE.md의 엔드포인트 표 참조)

- [ ] **Step 1: 라우터 복원 + 적응**

```bash
cd /home/james/projects/srtgo
for f in auth admin settings trains reservations macro ws; do
  git show 2f5ab41~1:web/backend/routers/$f.py > train_web/app/routers/$f.py
done
```
적응: import 경로만 수정.

- [ ] **Step 2: `train_web/app/server.py` 작성** (구 main.py를 factory 패턴으로 재구성)

```python
"""uvicorn app.server:make_app --factory 진입점 (mokdong 패턴)"""
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app import config, database
from app.routers import auth, admin, settings, trains, reservations, macro, ws


def make_app() -> FastAPI:
    app = FastAPI(title="train.james-seo.com", docs_url=None, redoc_url=None)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.on_event("startup")
    async def _startup():
        await database.init_db()

    @app.get("/api/health")
    async def health():
        return {"status": "ok"}

    for r in (auth, admin, settings, trains, reservations, macro, ws):
        app.include_router(r.router)

    static_dir = Path(__file__).resolve().parent.parent / "static"
    app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")
    return app
```
(구 main.py에 있던 미들웨어/이벤트 중 위에 없는 것이 있으면 — 예: 관리자 TG봇 기동 — 그대로 이관한다.)

- [ ] **Step 3: 실패하는 API 테스트 작성** — `train_web/tests/test_api.py`

```python
import os

os.environ["SRTGO_DB_PATH"] = "/tmp/train_api_test.db"
os.environ.setdefault("SRTGO_SECRET_KEY", "a" * 64)
os.environ.setdefault("SRTGO_JWT_SECRET", "b" * 64)

import pytest
from httpx import ASGITransport, AsyncClient

from app.server import make_app


@pytest.fixture
async def client():
    if os.path.exists("/tmp/train_api_test.db"):
        os.remove("/tmp/train_api_test.db")
    app = make_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        # startup 이벤트 수동 트리거
        async with app.router.lifespan_context(app):
            yield c


@pytest.mark.asyncio
async def test_health(client):
    r = await client.get("/api/health")
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_register_login_me_flow(client):
    r = await client.post("/api/user/register",
                          json={"username": "james", "password": "pw123456", "nickname": "J"})
    assert r.status_code == 200
    r = await client.post("/api/user/login",
                          json={"username": "james", "password": "pw123456"})
    token = r.json()["access_token"]
    r = await client.get("/api/user/me", headers={"Authorization": f"Bearer {token}"})
    assert r.json()["role"] == "admin"


@pytest.mark.asyncio
async def test_protected_route_rejects_anonymous(client):
    r = await client.get("/api/settings/SRT")
    assert r.status_code in (401, 403)
```
(복원된 라우터의 실제 요청/응답 스키마에 맞춰 필드명 조정. `/api/settings/SRT`가 실제 경로와 다르면 실제 보호 경로 하나로 대체.)

- [ ] **Step 4: 통과 확인 → Commit**

```bash
cd /home/james/projects/srtgo/train_web && .venv/bin/python -m pytest tests/ -v
cd /home/james/projects/srtgo && git add train_web && git commit -m "feat(train_web): API routers + app factory"
```

---

### Task 7: 정적 PWA 프론트엔드

**Files:**
- Create: `train_web/static/index.html`, `train_web/static/app.js`, `train_web/static/style.css`, `train_web/static/manifest.json`, `train_web/static/sw.js`

**Interfaces:**
- Consumes: Task 6의 API 전체 (same-origin이므로 `fetch('/api/...')`, WS는 `wss://` same-origin)
- Produces: 단일 SPA — 화면: 로그인/가입, 열차검색+예매(매크로 시작), 매크로 모니터, 예약확인(결제/취소/환불), 설정, 관리자(승인), 이력

- [ ] **Step 1: 앱 셸 작성** — `index.html` (해시 라우팅 SPA 셸)

```html
<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>기차 예매 — james-seo</title>
<link rel="manifest" href="/manifest.json">
<link rel="stylesheet" href="/style.css">
<meta name="theme-color" content="#1a1a2e">
</head>
<body>
<header id="topbar">
  <span class="brand">🚄 Train</span>
  <span id="user-badge"></span>
</header>
<main id="view"></main>
<nav id="bottom-nav">
  <a href="#/search">검색</a>
  <a href="#/macro">매크로</a>
  <a href="#/reservations">예약</a>
  <a href="#/history">이력</a>
  <a href="#/settings">설정</a>
</nav>
<script src="/app.js"></script>
</body>
</html>
```

- [ ] **Step 2: `app.js` 골격** — 인증 + 라우터 + API 클라이언트

```javascript
// ── API 클라이언트 ──
const API = {
  token: localStorage.getItem('token'),
  async req(method, path, body) {
    const r = await fetch(path, {
      method,
      headers: {
        'Content-Type': 'application/json',
        ...(this.token ? { Authorization: `Bearer ${this.token}` } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
    if (r.status === 401) { this.logout(); throw new Error('로그인이 필요합니다'); }
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.detail || `오류 ${r.status}`);
    return data;
  },
  get: (p) => API.req('GET', p),
  post: (p, b) => API.req('POST', p, b),
  put: (p, b) => API.req('PUT', p, b),
  del: (p) => API.req('DELETE', p),
  login(t) { this.token = t; localStorage.setItem('token', t); },
  logout() { this.token = null; localStorage.removeItem('token'); location.hash = '#/login'; },
};

// ── 해시 라우터 ──
const routes = {};           // '#/search': renderSearch, ...
function navigate() {
  const hash = location.hash || '#/search';
  const render = routes[hash.split('?')[0]] || routes['#/search'];
  if (!API.token && hash !== '#/register') return routes['#/login']();
  render();
}
window.addEventListener('hashchange', navigate);
window.addEventListener('load', navigate);
```

- [ ] **Step 3: 화면별 구현** (각 화면 = `routes['#/x'] = fn` 등록, `#view`에 innerHTML 렌더 + 이벤트 바인딩)

각 화면의 API 계약 (복원된 라우터의 실제 스키마를 확인하고 맞출 것):

| 화면 | 호출 |
|---|---|
| 로그인 `#/login` | `POST /api/user/login {username,password}` → `{access_token}`; 성공 시 `#/search` |
| 가입 `#/register` | `POST /api/user/register {username,password,nickname}` → "승인 대기" 안내 |
| 검색 `#/search` | `GET /api/trains/stations?rail_type=`, `POST /api/trains/search {rail_type,departure,arrival,date,time,passengers}` → 열차 리스트(잔여석 표시), 열차 다중선택 + 좌석유형/자동결제 선택 → `POST /api/macro/start` → `#/macro` 이동 |
| 매크로 `#/macro` | `GET /api/macro/list`, 각 태스크에 `new WebSocket(`${location.protocol==='https:'?'wss':'ws'}://${location.host}/ws/macro/${taskId}`)` 실시간 로그, `DELETE /api/macro/{id}` 취소 |
| 예약 `#/reservations` | `GET /api/reservations?rail_type=` → 목록, 결제/취소/환불 버튼 → 대응 POST |
| 설정 `#/settings` | `GET/PUT /api/settings/{category}` — SRT 계정, KTX 계정, 카드(번호/비번2자리/생년월일/유효기간), 텔레그램(token/chat_id), 선호 역 목록. 저장된 비밀값은 마스킹 표시 |
| 관리자 `#/admin` | role=admin일 때만 하단탭에 노출. `GET /api/admin/users`, 승인/거절/삭제 |
| 이력 `#/history` | `GET /api/macro/history` (라우터에 없으면 macro 라우터에 GET history 추가) |

스타일(`style.css`): 다크 테마, 모바일 우선(하단 탭 네비), 시스템 폰트. 별도 프레임워크 없음.

- [ ] **Step 4: PWA 마무리** — `manifest.json`(name "Train 예매", standalone, theme #1a1a2e, 아이콘은 이모지 기반 SVG data URI 또는 mokdong처럼 PNG 2종), `sw.js`(정적 자산 cache-first, `/api/`는 network-only)

- [ ] **Step 5: 수동 스모크**

```bash
cd /home/james/projects/srtgo/train_web
.venv/bin/uvicorn app.server:make_app --factory --host 127.0.0.1 --port 8773 &
curl -s http://127.0.0.1:8773/api/health
curl -s http://127.0.0.1:8773/ | head -5   # index.html 서빙 확인
```
Expected: `{"status":"ok"}` + HTML. 이후 Windows PC 브라우저에서 `http://<tailscale-ip>:8773` 접속해 가입→로그인→설정 저장 화면 흐름 확인 (이 시점은 Tailscale 접속이므로 uvicorn을 잠시 `--host 0.0.0.0`으로 띄워 확인 후 되돌린다).

- [ ] **Step 6: Commit**

```bash
cd /home/james/projects/srtgo && git add train_web/static && git commit -m "feat(train_web): static PWA frontend"
```

---

### Task 8: 실계정 검증 (수동 게이트)

**Files:**
- Create: `train_web/scripts/live_check.py`

**Interfaces:**
- Consumes: `rail_bridge` 전체

- [ ] **Step 1: 라이브 체크 스크립트 작성** — DB에 저장된 사용자 설정으로 SRT/KTX 로그인 + 내일 서울→부산 검색 1회만 수행하고 결과를 출력하는 스크립트 (예매/결제는 하지 않음)

```python
"""사용법: .venv/bin/python scripts/live_check.py <user_id> <SRT|KTX>
로그인 + 검색 1회. 예매/결제 절대 수행하지 않음."""
```
구현: `rail_bridge.create_rail(rail_type, user_id)` → `search_trains(내일, 서울→부산, 성인1)` → 열차 수와 첫 열차 출력.

- [ ] **Step 2: 사용자(james)가 웹 UI로 SRT/KTX 계정을 설정에 저장한 뒤 실행**

```bash
cd /home/james/projects/srtgo/train_web
.venv/bin/python scripts/live_check.py 1 SRT
.venv/bin/python scripts/live_check.py 1 KTX
```
Expected: 두 경우 모두 로그인 성공 + 열차 N건 출력. **KTX 실패 시 Task 4의 정합성 체크리스트로 돌아가 Kotlin과 재대조.** 로그인 재시도는 계정 잠금 위험이 있으니 실패 시 원인 분석 전 재실행 금지.

- [ ] **Step 3: Commit**

```bash
cd /home/james/projects/srtgo && git add train_web/scripts && git commit -m "feat(train_web): live check script"
```

---

### Task 9: 배포 (systemd + cloudflared)

**Files:**
- Create: `train_web/deploy/srtgo-train.service`, `train_web/deploy/README.md`
- Modify: `/home/james/.cloudflared/config.yml` (ingress 1줄)

**Interfaces:**
- Consumes: Task 7까지 완성된 앱
- Produces: `https://train.james-seo.com` 서비스

- [ ] **Step 1: systemd 유닛 작성** — `train_web/deploy/srtgo-train.service`

```ini
[Unit]
Description=SRT/KTX train reservation web (FastAPI, train.james-seo.com)
After=network-online.target
Wants=network-online.target

[Service]
User=james
WorkingDirectory=/home/james/projects/srtgo/train_web
ExecStart=/home/james/projects/srtgo/train_web/.venv/bin/uvicorn app.server:make_app --factory --host 127.0.0.1 --port 8773
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

- [ ] **Step 2: cloudflared ingress 추가** — `/home/james/.cloudflared/config.yml`의 `http_status:404` 줄 **위에**:

```yaml
  # SRT/KTX 기차 예매 (srtgo/train_web)
  - hostname: train.james-seo.com
    service: http://127.0.0.1:8773
```

- [ ] **Step 3: DNS 라우트 + 서비스 기동 (sudo는 사용자가 직접 실행 — `! <command>` 로 입력)**

```bash
# james 권한으로 가능:
/home/james/bin/cloudflared tunnel route dns bomicheck train.james-seo.com

# sudo 필요 — 사용자가 직접:
sudo cp /home/james/projects/srtgo/train_web/deploy/srtgo-train.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now srtgo-train
sudo systemctl restart cloudflared
```

- [ ] **Step 4: 종단 검증**

```bash
systemctl is-active srtgo-train cloudflared
curl -s https://train.james-seo.com/api/health
```
Expected: `active` ×2, `{"status":"ok"}`. 이후 휴대폰 브라우저에서 `https://train.james-seo.com` 접속 → 가입/로그인 → PWA 홈화면 추가 확인.

- [ ] **Step 5: Commit**

```bash
cd /home/james/projects/srtgo && git add train_web/deploy && git commit -m "feat(train_web): systemd unit + deploy docs"
```

---

## Self-Review 결과

1. **범위 커버리지**: 서버 상주(T9 systemd) ✓ / train.james-seo.com(T9 cloudflared) ✓ / mokdong 구조(단일 프로세스+정적 서빙, T6-7) ✓ / Kotlin 로직 기준(T3 바이패스 + T4 정합성 체크리스트 + T8 라이브 게이트) ✓ / 멀티유저 JWT(T2, T6) ✓ / 매크로+WS+텔레그램(T5) ✓
2. **알려진 유동 지점**: 구 web/ 복원 코드의 정확한 함수 시그니처는 복원 후 확정된다. T2/T5/T6의 테스트 코드는 "실제 시그니처에 맞춰 조정"을 명시했고, 각 태스크의 Produces 블록을 복원 후 갱신해 다음 태스크에 전달한다.
3. **타입/이름 일관성**: 라우터 경로·모듈명은 구 web/과 동일하게 유지(CLAUDE.md의 API 표가 그대로 유효). `Korail` 심볼은 rail_bridge에서 `KorailBypass`로 별칭 바인딩(T3-T4 일치).
