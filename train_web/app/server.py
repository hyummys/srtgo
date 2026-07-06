"""uvicorn app.server:make_app --factory 진입점

구 web/backend/main.py의 앱 조립 로직(미들웨어, DI, startup/shutdown)을
factory 패턴으로 재구성한 것. 로직은 그대로, 모듈 레벨 싱글턴만
함수 스코프로 옮겨 make_app()을 여러 번 호출해도(e.g. 테스트) 서로
독립적인 TaskManager/WSManager를 갖도록 했다.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.responses import JSONResponse

from app import config, database
from app.task_manager import TaskManager
from app.ws_manager import WSManager
from app.routers import auth, admin, settings, trains, reservations, macro, ws

# Paths that skip JWT auth (legacy web/backend/main.py::_PUBLIC_PATHS)
_PUBLIC_PATHS = {
    "/docs", "/openapi.json", "/redoc",
    "/api/health", "/api/user/register", "/api/user/login", "/api/trains/stations",
}


def make_app() -> FastAPI:
    task_manager = TaskManager()
    ws_manager = WSManager()
    bot_task_holder: dict[str, asyncio.Task | None] = {"task": None}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await database.init_db()

        # Start admin Telegram bot in background (no-op if not configured)
        from app.telegram_bot import start_polling_bot
        bot_task_holder["task"] = asyncio.create_task(start_polling_bot())

        yield

        bot_task = bot_task_holder["task"]
        if bot_task and not bot_task.done():
            bot_task.cancel()
            try:
                await bot_task
            except asyncio.CancelledError:
                pass

        for task_info in task_manager.list_active():
            task_manager.cancel_task(task_info["task_id"])

    app = FastAPI(
        title="train.james-seo.com",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # JWT auth middleware (legacy: main.py::auth_middleware)
    @app.middleware("http")
    async def auth_middleware(request: Request, call_next):
        if request.method == "OPTIONS":
            return await call_next(request)
        path = request.url.path
        # Only /api/* routes carry JWT-protected data; everything else (the
        # static SPA shell — index.html/app.js/style.css/manifest/sw.js/icons
        # — and /ws/* (UUID-gated, see ws.py) must stay reachable without a
        # token, since the browser has no token before the user logs in via
        # the app itself. Task 7 (frontend) surfaced this: the static mount
        # added in Task 6 was still being caught by this middleware because
        # only a handful of /api/* paths were allow-listed. Per-route
        # `Depends(get_current_user)` inside each /api/* router remains the
        # actual enforcement layer (see task-6-report.md concern 5); this
        # middleware is just the coarse gate in front of it.
        if not path.startswith("/api/") or path in _PUBLIC_PATHS:
            return await call_next(request)

        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return JSONResponse(
                status_code=401,
                content={"detail": "Missing Authorization header", "code": "TOKEN_REQUIRED"},
            )

        from app.jwt_auth import decode_token
        from jose import JWTError
        token = auth_header[7:]
        try:
            decode_token(token)
        except JWTError:
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or expired token", "code": "TOKEN_INVALID"},
            )

        return await call_next(request)

    # App-shell 정적 파일은 항상 재검증하게 만든다. StaticFiles 기본값은
    # Cache-Control: max-age=14400(4시간)이라, 배포 후에도 브라우저/PWA가
    # 최대 4시간 동안 옛 index.html/app.js/style.css를 캐시에서 서빙하고
    # 서비스워커의 network-first조차 이 HTTP 캐시에서 옛 파일을 받아온다.
    # no-cache로 바꾸면 매 요청 ETag 재검증(대개 304)만 하므로 배포가
    # 즉시 반영되면서도 대역폭 낭비는 없다. 아이콘(.png)은 그대로 장기 캐시.
    _SHELL_SUFFIXES = (".html", ".js", ".css", ".json", ".webmanifest")

    @app.middleware("http")
    async def shell_no_cache(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if not path.startswith("/api/") and (
            path == "/" or path.endswith(_SHELL_SUFFIXES)
        ):
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/api/health")
    async def health():
        return {"status": "ok"}

    # Wire shared TaskManager/WSManager into macro/ws routers (legacy: main.py init(tm, wm))
    macro.init(task_manager, ws_manager)
    ws.init(task_manager, ws_manager)

    app.include_router(auth.router, prefix="/api")
    app.include_router(admin.router, prefix="/api")
    app.include_router(settings.router, prefix="/api")
    app.include_router(trains.router, prefix="/api")
    app.include_router(reservations.router, prefix="/api")
    app.include_router(macro.router, prefix="/api")
    app.include_router(ws.router)

    # Static SPA mount LAST so it never shadows /api or /ws routes.
    # train_web/static/ is empty until Task 7 (frontend build output) lands;
    # StaticFiles(html=True) mounted on an empty dir would 404 every request
    # anyway, so guard the mount on the dir actually having content to avoid
    # any startup-time surprises and keep behavior obviously correct either way.
    static_dir = Path(__file__).resolve().parent.parent / "static"
    if static_dir.is_dir() and any(static_dir.iterdir()):
        app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")

    return app
