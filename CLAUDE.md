# CLAUDE.md — KTX 예매 자동화 프로젝트 가이드

> 이 문서는 이 리포의 단일 진실 소스(Single Source of Truth)다.
> Claude Code 세션 재개 시 자동으로 참고된다.

---

## 프로젝트 개요

KTX 취소표(잔여석)를 자동으로 잡는 매크로. 세 덩어리로 구성된다.

| 디렉터리 | 내용 | 수정 |
|---|---|---|
| `srtgo/` | upstream 코어 엔진 (SRT/KTX API 클라이언트 + CLI) | **절대 금지** |
| `train_web/` | 웹앱 (FastAPI + PWA). 실제 운영 중 | 여기서 개발 |
| `srt_android/` | Kotlin/Compose 안드로이드 앱. 코어를 Kotlin으로 포팅한 별도 클라이언트 | 독립 |

`train_web`과 `srt_android`는 **서로 통신하지 않는다.** 안드로이드 앱은 웹 API를
쓰지 않고 코레일/SR API를 직접 호출하는 네이티브 클라이언트다.

### 핵심 규칙

1. **`srtgo/` 폴더 절대 수정 금지** — upstream 패키지. 동작을 바꿔야 하면
   상속·래핑으로 우회한다 (예: `train_web/app/rail/ktx_bypass.py`).
2. 웹앱 변경은 전부 `train_web/` 안에서.
3. 운영 서비스가 돌고 있다 → 프로세스를 죽일 때 **광역 `pkill` 금지**, PID/포트로만.

---

## 2026-09 고속철도 통합 (중요)

2026년 SRT와 KTX가 통합됐다. **이 앱은 KTX(코레일) 단일 레일만 다룬다.**

- 2026-08-03: SRT앱 + 코레일톡 → 통합앱 `코레일+`
- 2026-09-01 운행 열차부터: 구 SRT 노선도 **코레일에서 KTX 열차로 예매**
- 수서·동탄·평택지제 등 구 SRT 전용역이 코레일 역 코드를 받았다 (수서 = `0551`)
- 옛 SRT 편성번호(3xx·6xx)는 코레일 API에서 `KTX-산천`으로 조회된다
- `app.srail.or.kr` SRT API는 더 이상 조회되지 않음 (`NET000001`)

그래서 코드에서 SRT 레일이 **완전히 제거**됐다. `rail_type` 파라미터, SRT/KTX
선택 UI, `srtgo.srt.SRT` 임포트가 전부 없어졌다. `settings` 테이블의
`category='SRT'` 행은 `database._migrate_srt_to_ktx()`가 지운다 (단,
`("SRT","options")`는 원래 KTX 전용 옵션이 잘못 저장돼 있던 것이라
`("KTX","options")`로 이관한다).

`macro_history.rail_type` 컬럼은 과거 이력을 읽기 위해 남겨뒀고, 새 행은 항상
`"KTX"`로 들어간다.

> 역을 추가할 때는 **반드시 실제 코레일 `ScheduleView` 응답으로 조회를 확인**한 뒤
> `rail_bridge.EXTRA_STATIONS`에 넣는다. 코레일은 역 코드가 아니라 역명 문자열을
> 받으므로(`txtGoStart`) 이름만 맞으면 동작한다.

---

## train_web 구조

```
train_web/
├── .env                    # 환경변수 (gitignore)
├── data/train.db           # SQLite (gitignore)
├── requirements.txt
├── app/
│   ├── config.py           # .env 로딩, DB 경로, JWT/TG 설정
│   ├── server.py           # make_app() 팩토리 — 미들웨어, 라우터, 정적 마운트
│   ├── models.py           # Pydantic 모델
│   ├── database.py         # aiosqlite CRUD + 스키마 마이그레이션
│   ├── jwt_auth.py         # JWT 생성/검증, bcrypt, FastAPI Depends
│   ├── crypto.py           # 자격증명 암호화 (Fernet)
│   ├── rail_bridge.py      # 코어 어댑터: STATIONS, RailBridge, 직렬화
│   ├── rail/ktx_bypass.py  # KorailBypass — MACRO 우회 클라이언트
│   ├── task_manager.py     # 매크로 백그라운드 스레드
│   ├── ws_manager.py       # WebSocket 브로드캐스트
│   ├── telegram_bot.py     # 관리자 승인 봇 + 예약 성공 알림
│   └── routers/
│       ├── auth.py         # /api/user/*, /api/auth/*
│       ├── admin.py        # /api/admin/users
│       ├── settings.py     # /api/settings/*
│       ├── trains.py       # /api/trains/*
│       ├── reservations.py # /api/reservations/*
│       ├── macro.py        # /api/macro/*
│       └── ws.py           # /ws/macro/{task_id}
├── static/                 # PWA (바닐라 JS SPA — 빌드 없음)
│   ├── index.html, app.js, style.css
│   ├── manifest.json, sw.js, icons/
├── tests/                  # pytest (39개)
├── deploy/                 # systemd 유닛 + 배포 절차
└── docs/kotlin-parity-checklist.md   # 안드로이드↔코어 동등성 기록
```

> **프론트엔드에 빌드 단계가 없다.** `static/`은 바닐라 JS 해시라우팅 SPA이고
> FastAPI가 그대로 서빙한다. Next.js/npm 아니다 — 파일 고치면 바로 반영된다.

### 기술 스택

| 영역 | 기술 |
|---|---|
| 백엔드 | Python 3.10, FastAPI, uvicorn, aiosqlite |
| 인증 | python-jose (JWT HS256, 7일), bcrypt (**passlib 아님**) |
| DB | SQLite (`data/train.db`), `init_db()` 자동 마이그레이션 |
| 암호화 | cryptography (Fernet) — 코레일 자격증명, 카드정보, TG 토큰 |
| 프론트 | 바닐라 JS SPA + PWA (서비스워커) |
| 코어 | `srtgo` 패키지, curl_cffi (`impersonate="chrome131_android"`) |

---

## 실행

```bash
cd train_web

# 최초 1회
python -m venv .venv
.venv/bin/pip install -e ..            # srtgo 코어 (리포 루트)
.venv/bin/pip install -r requirements.txt

# 개발 서버
.venv/bin/uvicorn app.server:make_app --factory --reload --port 8773

# 테스트
.venv/bin/python -m pytest tests/ -q
```

`http://localhost:8773` — API와 PWA가 같은 포트에서 서빙된다.

### 환경변수 (`train_web/.env`)

```env
SRTGO_SECRET_KEY=<hex-64>       # 자격증명 암호화 키 (필수 — 없으면 재시작 시 유실)
SRTGO_JWT_SECRET=<hex-64>       # JWT 서명 키 (미설정 시 SECRET_KEY 재사용)
SRTGO_ADMIN_TG_TOKEN=<봇 토큰>   # 관리자 승인 텔레그램 봇 (선택)
SRTGO_ADMIN_TG_CHAT_ID=<채팅 ID> # (선택)
SRTGO_CORS_ORIGINS=https://train.james-seo.com
SRTGO_DB_PATH=<경로>            # 기본: train_web/data/train.db
```

키 생성: `python -c "import secrets; print(secrets.token_hex(32))"`

---

## 운영 배포

`https://train.james-seo.com` — systemd + Cloudflare Tunnel.

```
ktx-train.service     uvicorn app.server:make_app --factory --host 127.0.0.1 --port 8773
cloudflared.service   공용 멀티앱 터널 "bomicheck" (6개 도메인 공유)
```

- 유닛 정의: `train_web/deploy/ktx-train.service` → `/etc/systemd/system/`
- 터널 ingress: `~/.cloudflared/config.yml` (`train.james-seo.com → 127.0.0.1:8773`)
- 자세한 절차·트러블슈팅: `train_web/deploy/README.md`

**sudo가 필요한 작업은 Claude Code가 직접 못 한다** (헤드리스, 대화형 인증 불가).
사용자가 `! sudo ...` 형태로 직접 실행해야 한다.

### 배포 반영 절차

```bash
sudo systemctl restart ktx-train        # 코드 변경 반영 (DB 마이그레이션도 이때 실행)
```

정적 파일(`static/`)만 바꿨다면 재시작 없이도 반영된다 — 앱 셸은
`Cache-Control: no-cache`로 서빙되고 서비스워커도 network-first다. 단
`sw.js`의 캐시 전략 자체를 바꿨으면 `CACHE_NAME`을 올린다.

### cloudflared 주의 (실제로 당한 사고)

**설정을 바꿨을 때 SIGHUP을 보내면 안 된다.** cloudflared는 SIGHUP에 설정을
리로드하지 않고 그냥 종료하고, systemd는 SIGHUP 종료를 "정상 종료"로 분류한다.
2026-09-07에 이 조합으로 터널이 **3일간 죽어서 6개 앱 전부 Error 1033**이 났다.

```bash
sudo systemctl restart cloudflared      # 설정 변경 반영은 이것만
```

재발 방지로 `/etc/systemd/system/cloudflared.service.d/restart.conf` 드롭인에
`Restart=always`를 넣어뒀다 (원본 유닛은 `Restart=on-failure`라 안 걸렸다).

터널 진단:
```bash
cloudflared tunnel info bomicheck                       # 커넥터 등록 여부
cloudflared tunnel --config ~/.cloudflared/config.yml ingress validate
```

---

## 인증·권한

- JWT 기반 다중 사용자 (HS256, 7일 만료)
- **첫 가입자 = 자동 admin** (auto-approved). 이후 가입자는 admin 승인 필요
  (관리자 페이지 또는 텔레그램 봇)
- 사용자별 설정 격리 — `settings`/`macro_history`에 `user_id`
- 코레일 자격증명은 사용자별로 Fernet 암호화 저장

---

## API

### 공개 (인증 불필요)
| Method | Path |
|---|---|
| GET | `/api/health` |
| POST | `/api/user/register` |
| POST | `/api/user/login` |
| GET | `/api/trains/stations` |

### JWT 필요
| Method | Path | 설명 |
|---|---|---|
| GET | `/api/user/me` | 내 정보 |
| POST | `/api/auth/login` | 코레일 계정 저장 + 로그인 검증 |
| GET | `/api/auth/status` | `{logged_in, id}` |
| GET/PUT | `/api/settings/stations` | 즐겨찾는 역 |
| GET/PUT | `/api/settings/defaults` | 검색 기본값 |
| GET/PUT | `/api/settings/options` | 예매 옵션 (`ktx` = KTX만 검색) |
| GET/PUT | `/api/settings/card` | 카드 (자동결제용) |
| GET/PUT | `/api/settings/telegram` | 알림 봇 |
| POST | `/api/trains/search` | 열차 검색 |
| GET | `/api/reservations` | 예약·발권 목록 |
| POST | `/api/reservations/pay` | 카드 결제 |
| DELETE | `/api/reservations/{예약번호}` | 취소/환불 |
| POST | `/api/macro/start` | 매크로 시작 |
| GET | `/api/macro/active` | 실행 중 목록 |
| GET/DELETE | `/api/macro/{task_id}` | 상태 조회 / 취소 |

### Admin 전용
`GET /api/admin/users`, `PUT /api/admin/users/{target_id}/approve`,
`PUT /api/admin/users/{target_id}/reject`, `DELETE /api/admin/users/{target_id}`

### WebSocket
`/ws/macro/{task_id}` — 매크로 실시간 진행. **인증 없음** (task_id가 UUID라 추측 불가)

> API 경로에 `rail_type`이 없다. KTX 단일 앱이다.

---

## DB 스키마

```sql
CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    nickname TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user',       -- 'admin' | 'user'
    status TEXT NOT NULL DEFAULT 'pending',  -- 'pending' | 'approved' | 'rejected'
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE settings (
    user_id INTEGER NOT NULL DEFAULT 0,
    category TEXT NOT NULL,   -- 'KTX' | 'card' | 'telegram'
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    encrypted INTEGER DEFAULT 0,
    updated_at TEXT DEFAULT (datetime('now')),
    UNIQUE(user_id, category, key)
);

CREATE TABLE macro_history (
    id TEXT PRIMARY KEY,                     -- task_id (UUID)
    user_id INTEGER NOT NULL DEFAULT 0,
    rail_type TEXT NOT NULL,                 -- 항상 'KTX' (과거 SRT 이력 존재)
    departure TEXT NOT NULL, arrival TEXT NOT NULL,
    date TEXT NOT NULL, time TEXT NOT NULL,
    passengers_json TEXT NOT NULL,
    seat_type TEXT NOT NULL,
    auto_pay INTEGER DEFAULT 0,
    selected_trains_json TEXT NOT NULL,
    status TEXT DEFAULT 'pending',
    attempts INTEGER DEFAULT 0,
    elapsed_seconds REAL DEFAULT 0,
    result_text TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    finished_at TEXT
);
```

암호화 대상(`database.ENCRYPTED_FIELDS`): `KTX/id`, `KTX/pass`,
`card/number`, `card/password`, `card/birthday`, `card/expire`, `telegram/token`

스키마 생성·마이그레이션은 `database.init_db()`에서 자동 실행된다 (앱 시작 시).

---

## 하드윈 교훈 (다시 밟지 말 것)

1. **`passlib` 사용 금지** — bcrypt와 비호환. `bcrypt` 모듈을 직접 쓴다.
2. **JWT `sub`는 문자열이어야 한다** — 토큰 생성 시 `str(user_id)`,
   읽을 때 `int(payload["sub"])`.
3. **KTX는 `KorailBypass`를 써야 한다** — `srtgo.ktx.Korail`은 옛
   `smart.letskorail.com` API를 쓰고 MACRO 차단에 걸린다. `rail_bridge`가
   `Korail` 이름을 `KorailBypass`에 바인딩해 모든 경로가 우회 클라이언트를
   타게 한다. 테스트(`test_rail_bridge.py`)가 이 불변식을 고정한다.
4. **예약대기(standby)를 좌석으로 착각하지 말 것** — `is_seat_available()`의
   `allow_standby=False`(기본값)가 1차 방어선이고, `task_manager`가 예매 결과가
   예약대기면 결제 전에 취소하고 계속 도는 2차 방어선이다.
5. **cloudflared에 SIGHUP 금지** (위 "cloudflared 주의" 참고).
6. **`ticket_info()` 반환 모양** — `srtgo/ktx.py` 원본은 좌석이 비면 `[]`/`None`을
   돌려주는데 호출부가 2-튜플로 언패킹한다. `ktx_bypass.py`에서 모양만 맞춰뒀다.

---

## 작업 흐름

- 코어 동작을 바꿔야 하면 `srtgo/`를 고치지 말고 `train_web/app/rail/`에서 상속·래핑
- 코레일 API 동작이 의심되면 추측하지 말고 **실제로 호출해서 확인** —
  `search_schedule`(`ScheduleView`)은 로그인 없이 GET으로 조회된다
- 사용자 코레일 계정으로 로그인 테스트는 신중히 (MACRO 차단·계정 잠김 위험)
- 커밋 전 `pytest tests/`
- 프론트 변경은 헤드리스 브라우저로 확인 가능 (playwright MCP)
