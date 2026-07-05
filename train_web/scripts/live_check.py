#!/usr/bin/env python3
"""사용법: .venv/bin/python scripts/live_check.py <user_id> <SRT|KTX>

DB에 저장된 사용자의 SRT/KTX 계정으로 로그인 후, 내일 날짜 기준 열차를
1회 검색합니다 (SRT: 수서->부산, KTX: 서울->부산, 성인 1명).

경고: 이 스크립트는 실계정으로 실제 로그인을 수행합니다. 예매/결제는
절대 수행하지 않습니다 (로그인 + 검색만). 로그인 실패 시 계정 잠금
위험이 있으므로 원인 분석 없이 재실행하지 마세요.

실행 위치: train_web/ 디렉터리에서 실행해야 합니다.
"""
from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timedelta
from pathlib import Path

# train_web/ 을 sys.path에 추가해 `from app import ...`가 동작하도록 함
# (pytest는 tests/__init__.py로 인해 자동으로 처리하지만, 이 스크립트는
# 직접 실행되므로 수동으로 추가해야 함).
_TRAIN_WEB_ROOT = Path(__file__).resolve().parent.parent
if str(_TRAIN_WEB_ROOT) not in sys.path:
    sys.path.insert(0, str(_TRAIN_WEB_ROOT))

from app import database  # noqa: E402
from app.rail_bridge import RailBridge, build_passengers  # noqa: E402

# SRT는 "서울역"이 없어 출발역으로 "수서"를 사용, KTX는 "서울" 사용.
DEPARTURES = {"SRT": "수서", "KTX": "서울"}
ARRIVAL = "부산"
SEARCH_TIME = "060000"


def _usage_and_exit(message: str | None = None) -> None:
    if message:
        print(f"오류: {message}", file=sys.stderr)
    print(__doc__ or "", file=sys.stderr)
    sys.exit(1)


def _parse_args(argv: list[str]) -> tuple[int, str]:
    if len(argv) != 2:
        _usage_and_exit("정확히 2개의 인자가 필요합니다: <user_id> <SRT|KTX>")

    raw_user_id, rail_type = argv[0], argv[1].upper()

    if rail_type not in ("SRT", "KTX"):
        _usage_and_exit(f"지원하지 않는 rail_type입니다: {argv[1]!r} (SRT 또는 KTX만 가능)")

    try:
        user_id = int(raw_user_id)
    except ValueError:
        _usage_and_exit(f"user_id는 정수여야 합니다: {raw_user_id!r}")

    return user_id, rail_type


async def _load_credentials(user_id: int, rail_type: str) -> tuple[str, str]:
    """DB에서 사용자의 레일 계정을 읽어온다 (get_setting이 암호화된 값을 자동 복호화)."""
    rail_id = await database.get_setting(rail_type, "id", user_id=user_id)
    rail_pass = await database.get_setting(rail_type, "pass", user_id=user_id)

    if not rail_id or not rail_pass:
        _usage_and_exit(
            f"{rail_type} 계정 설정 없음 (user_id={user_id}). "
            "웹 UI(/auth/login)에서 먼저 계정을 저장한 뒤 다시 시도하세요."
        )

    return rail_id, rail_pass


async def _run(user_id: int, rail_type: str) -> None:
    rail_id, rail_pass = await _load_credentials(user_id, rail_type)

    dep = DEPARTURES[rail_type]
    arr = ARRIVAL
    date = (datetime.now() + timedelta(days=1)).strftime("%Y%m%d")
    passengers = build_passengers(rail_type, {"adult": 1})

    print(f"[{rail_type}] user_id={user_id} 로그인 시도 중...")
    bridge = RailBridge(rail_type, rail_id, rail_pass, verbose=False)
    info = await bridge.login()
    print(f"로그인 성공: {info}")

    print(f"검색 1회 수행: {dep} -> {arr}, {date} {SEARCH_TIME}, 성인 1명 (예매/결제 없음)")
    trains = await bridge.search(dep, arr, date, SEARCH_TIME, passengers)

    print(f"검색 결과: {len(trains)}건")
    if trains:
        print(f"첫 열차: {trains[0]}")


def main() -> None:
    user_id, rail_type = _parse_args(sys.argv[1:])
    asyncio.run(_run(user_id, rail_type))


if __name__ == "__main__":
    main()
