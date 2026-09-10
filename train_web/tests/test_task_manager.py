import asyncio
import json
import os
import uuid

import pytest

os.environ["SRTGO_DB_PATH"] = "/tmp/train_test.db"
os.environ.setdefault("SRTGO_SECRET_KEY", "a" * 64)
os.environ.setdefault("SRTGO_JWT_SECRET", "b" * 64)

from app import database, task_manager
from app.rail_bridge import TrainType


@pytest.fixture(autouse=True)
def clean_db():
    if os.path.exists("/tmp/train_test.db"):
        os.remove("/tmp/train_test.db")
    asyncio.run(database.init_db())
    yield


# ---------------------------------------------------------------------------
# FakeRail: stands in for the real Korail client. task_manager.py binds
# `Korail` directly (imported from .rail_bridge at module scope) and
# instantiates it itself in MacroTask._relogin() — it never goes through
# RailBridge's async wrapper. So the fake must match the raw client surface
# task_manager actually calls: __init__(user_id, password), search_train(...),
# reserve(train, passengers, seat_option). It also records the `train_type`
# kwarg so the ktx_only -> TrainType threading can be asserted below.
#
# `is_seat_available` / `serialize_ktx_reservation` are also imported directly
# into task_manager's namespace from rail_bridge; they expect real KTXTrain /
# Reservation objects (already covered by the rail_bridge tests), so they're
# monkeypatched here too to keep this test focused on task_manager's own
# orchestration logic (retry loop, status transitions, event emission) rather
# than re-testing rail_bridge's serialization.
# ---------------------------------------------------------------------------

class FakeRail:
    def __init__(self, user_id, password, verbose=False):
        self.user_id = user_id
        self.password = password
        self.logined = True  # read by _relogin()

    def search_train(self, dep, arr, date, time, passengers, **kwargs):
        FAKE_STATE["search_calls"] += 1
        FAKE_STATE["last_train_type"] = kwargs.get("train_type")
        return ["FAKE_TRAIN"]

    def reserve(self, train, passengers, seat_option):
        return {"reservation_number": "R-TEST-1", "train_name": "TEST-KTX",
                "train_number": "101", "dep_date": "20260101", "dep_time": "100000",
                "dep_station": "서울", "arr_time": "120000", "arr_station": "부산",
                "total_cost": 59800}


FAKE_STATE = {"search_calls": 0, "force_unavailable": False, "last_train_type": None,
              "last_allow_standby": None}


def fake_is_seat_available(train, seat_type_str, allow_standby=False):
    FAKE_STATE["last_allow_standby"] = allow_standby
    if FAKE_STATE["force_unavailable"]:
        return False
    # 브리핑 요구사항: search 3회째에 좌석이 생긴 것처럼 동작
    return FAKE_STATE["search_calls"] >= 3


def fake_serialize_ktx_reservation(rsv):
    return dict(rsv)


@pytest.fixture(autouse=True)
def patch_rail(monkeypatch):
    FAKE_STATE["search_calls"] = 0
    FAKE_STATE["force_unavailable"] = False
    FAKE_STATE["last_train_type"] = None
    FAKE_STATE["last_allow_standby"] = None
    monkeypatch.setattr(task_manager, "Korail", FakeRail)
    monkeypatch.setattr(task_manager, "is_seat_available", fake_is_seat_available)
    monkeypatch.setattr(task_manager, "serialize_ktx_reservation", fake_serialize_ktx_reservation)


def _make_task(tm, on_event, loop, *, force_unavailable=False, **extra):
    return tm.create_task(
        search_params={"dep": "서울", "arr": "부산", "date": "20260101", "time": "100000"},
        train_indices=[0],
        passengers=[],
        seat_type_str="GENERAL_FIRST",
        auto_pay=False,
        card_info=None,
        on_event=on_event,
        loop=loop,
        user_id="test_id",
        password="test_pw",
        app_user_id=1,
        **extra,
    )


async def _save_macro_row(task_id: str):
    """Mirrors the real macro router's persistence (Task 6, not yet restored):
    task_manager.py itself has no database coupling for macro_history (verified
    by reading the restored source — it only touches `.database` for reading
    telegram settings inside _send_telegram). The router is the one that calls
    database.save_macro() on start and database.update_macro() from its
    on_event hook. This helper + the on_event callback below reproduce that
    wiring so the lifecycle test can prove persistence actually works end to
    end, without changing task_manager.py's restored logic."""
    await database.save_macro({
        "id": task_id,
        "user_id": 1,
        "rail_type": "KTX",
        "departure": "서울",
        "arrival": "부산",
        "date": "20260101",
        "time": "100000",
        "passengers_json": "[]",
        "seat_type": "GENERAL_FIRST",
        "auto_pay": 0,
        "selected_trains_json": "[0]",
        "status": "running",
    })


@pytest.mark.asyncio
async def test_macro_task_lifecycle(monkeypatch):
    tm = task_manager.TaskManager()
    loop = asyncio.get_running_loop()
    finished = asyncio.Event()

    async def on_event(task_id, data):
        if data.get("type") in ("success", "failed", "cancelled"):
            await database.update_macro(
                task_id,
                status=data["type"],
                attempts=data.get("attempts", 0),
                elapsed_seconds=data.get("elapsed", 0),
                result_text=json.dumps(data.get("reservation", {}), ensure_ascii=False),
                finished_at="2026-01-01T00:00:00",
            )
            finished.set()

    task = _make_task(tm, on_event, loop)
    task_id = task.task_id

    # 1. start returns a task id (a real UUID string)
    assert uuid.UUID(task_id)

    await _save_macro_row(task_id)
    tm.start_task(task_id)

    # 2. task appears in the active list right after starting
    active_ids = [t["task_id"] for t in tm.list_active(app_user_id=1)]
    assert task_id in active_ids

    # 5. a fake successful reservation (3rd search attempt) completes the task
    await asyncio.wait_for(finished.wait(), timeout=15)
    assert task.status == "success"
    assert FAKE_STATE["search_calls"] >= 3

    # 4. macro_history row recorded (persisted via the on_event hook, see
    # _save_macro_row docstring above for why task_manager.py itself doesn't
    # touch the DB)
    row = await database.get_macro(task_id)
    assert row is not None
    assert row["status"] == "success"
    assert row["result_text"]

    # finished task no longer counts as "active"
    active_ids = [t["task_id"] for t in tm.list_active(app_user_id=1)]
    assert task_id not in active_ids

    task._thread.join(timeout=2)


@pytest.mark.asyncio
async def test_macro_task_emits_failed_on_login_failure(monkeypatch):
    """FakeRail whose constructor always raises -> _relogin() swallows the
    exception internally (emits a non-terminal `error`) and leaves
    self._client None, so _run()'s `if self._client is None` branch fires.
    That must produce exactly one terminal `failed` event carrying
    attempts/elapsed (see task_manager.py's _emit_failed), which is what
    routers/macro.py's on_event needs to move the macro_history row out of
    'running'. Task status must end up 'failed', not stuck."""

    class AlwaysFailRail:
        def __init__(self, user_id, password, verbose=False):
            raise ConnectionError("simulated login failure")

    monkeypatch.setattr(task_manager, "Korail", AlwaysFailRail)

    tm = task_manager.TaskManager()
    loop = asyncio.get_running_loop()
    events = []
    finished = asyncio.Event()

    async def on_event(task_id, data):
        events.append(data)
        if data.get("type") in ("success", "failed", "cancelled"):
            await database.update_macro(
                task_id,
                status=data["type"],
                attempts=data.get("attempts", 0),
                elapsed_seconds=data.get("elapsed", 0),
                result_text=json.dumps(data.get("reservation", {}), ensure_ascii=False),
                finished_at="2026-01-01T00:00:00",
            )
            finished.set()

    task = _make_task(tm, on_event, loop)
    task_id = task.task_id

    await _save_macro_row(task_id)
    tm.start_task(task_id)

    await asyncio.wait_for(finished.wait(), timeout=10)
    task._thread.join(timeout=2)

    assert task.status == "failed"

    failed_events = [e for e in events if e.get("type") == "failed"]
    assert len(failed_events) == 1
    assert failed_events[0]["attempts"] == 0
    assert "elapsed" in failed_events[0]
    assert "message" in failed_events[0]

    # No non-terminal "error" event should have leaked through as the final
    # word — the terminal "failed" event must be what on_event/DB saw last.
    row = await database.get_macro(task_id)
    assert row is not None
    assert row["status"] == "failed"

    # finished (failed) task no longer counts as "active"
    active_ids = [t["task_id"] for t in tm.list_active(app_user_id=1)]
    assert task_id not in active_ids


@pytest.mark.asyncio
async def test_cancel_removes_task_from_active_list(monkeypatch):
    FAKE_STATE["force_unavailable"] = True  # never finds a seat -> stays running

    tm = task_manager.TaskManager()
    loop = asyncio.get_running_loop()

    async def on_event(task_id, data):
        pass

    task = _make_task(tm, on_event, loop, force_unavailable=True)
    task_id = task.task_id

    await _save_macro_row(task_id)
    tm.start_task(task_id)

    # give the background thread a moment to actually start running
    await asyncio.sleep(0.05)
    active_ids = [t["task_id"] for t in tm.list_active(app_user_id=1)]
    assert task_id in active_ids

    # 3. cancel removes it from the active list
    tm.cancel_task(task_id)
    active_ids = [t["task_id"] for t in tm.list_active(app_user_id=1)]
    assert task_id not in active_ids
    assert task.status == "cancelled"

    task._thread.join(timeout=2)


# ---------------------------------------------------------------------------
# Requirement 3: "KTX만" option threading.
# MacroTask._run must pass `train_type=TrainType.KTX` to search_train() when
# ktx_only=True, and `train_type=TrainType.ALL` when ktx_only=False, so the
# macro's re-search uses the exact same filter as the initial /trains/search
# that produced the train_indices the user selected (index consistency —
# see rail_bridge.py / routers/trains.py).
# ---------------------------------------------------------------------------

def _make_ktx_task(tm, on_event, loop, *, ktx_only):
    return tm.create_task(
        search_params={"dep": "서울", "arr": "부산", "date": "20260101", "time": "100000"},
        train_indices=[0],
        passengers=[],
        seat_type_str="GENERAL_FIRST",
        auto_pay=False,
        card_info=None,
        on_event=on_event,
        loop=loop,
        user_id="test_id",
        password="test_pw",
        app_user_id=1,
        ktx_only=ktx_only,
    )


async def _wait_for_search_call(timeout=5.0):
    waited = 0.0
    step = 0.05
    while FAKE_STATE["search_calls"] < 1 and waited < timeout:
        await asyncio.sleep(step)
        waited += step
    assert FAKE_STATE["search_calls"] >= 1, "search_train was never called"


@pytest.mark.asyncio
async def test_ktx_only_true_passes_ktx_train_type():
    FAKE_STATE["force_unavailable"] = True  # keep looping so we can inspect + cancel

    tm = task_manager.TaskManager()
    loop = asyncio.get_running_loop()

    async def on_event(task_id, data):
        pass

    task = _make_ktx_task(tm, on_event, loop, ktx_only=True)
    tm.start_task(task.task_id)

    await _wait_for_search_call()
    tm.cancel_task(task.task_id)
    task._thread.join(timeout=2)

    assert FAKE_STATE["last_train_type"] == TrainType.KTX
    assert FAKE_STATE["last_train_type"] == "100"


@pytest.mark.asyncio
async def test_ktx_only_false_passes_all_train_type():
    FAKE_STATE["force_unavailable"] = True

    tm = task_manager.TaskManager()
    loop = asyncio.get_running_loop()

    async def on_event(task_id, data):
        pass

    task = _make_ktx_task(tm, on_event, loop, ktx_only=False)
    tm.start_task(task.task_id)

    await _wait_for_search_call()
    tm.cancel_task(task.task_id)
    task._thread.join(timeout=2)

    assert FAKE_STATE["last_train_type"] == TrainType.ALL
    assert FAKE_STATE["last_train_type"] == "109"


# ---------------------------------------------------------------------------
# 예약대기(standby) 차단.
# MacroTask는 allow_standby 플래그를 is_seat_available()에 그대로 넘겨야 하고,
# 기본값은 False여야 한다 — 좌석이 없는 열차에서 예약대기가 잡히는 것을 막는
# 1차 방어선(rail_bridge.is_seat_available)이 이 플래그로 동작하기 때문이다.
# ---------------------------------------------------------------------------

async def _wait_for_availability_check(timeout=5.0):
    waited = 0.0
    while FAKE_STATE["last_allow_standby"] is None and waited < timeout:
        await asyncio.sleep(0.05)
        waited += 0.05
    assert FAKE_STATE["last_allow_standby"] is not None, "is_seat_available was never called"


@pytest.mark.parametrize("allow_standby", [None, False, True])
@pytest.mark.asyncio
async def test_allow_standby_is_threaded_to_seat_check(allow_standby):
    FAKE_STATE["force_unavailable"] = True  # 계속 돌게 두고 플래그만 관찰

    tm = task_manager.TaskManager()
    loop = asyncio.get_running_loop()

    async def on_event(task_id, data):
        pass

    extra = {} if allow_standby is None else {"allow_standby": allow_standby}
    task = _make_task(tm, on_event, loop, **extra)
    tm.start_task(task.task_id)

    await _wait_for_availability_check()
    tm.cancel_task(task.task_id)
    task._thread.join(timeout=2)

    # 인자를 생략하면 False가 기본값이어야 한다.
    assert FAKE_STATE["last_allow_standby"] is bool(allow_standby)


class StandbyRail(FakeRail):
    """예매 결과가 항상 예약대기로 돌아오는 클라이언트 (검색~예매 사이 매진)."""

    cancelled = []

    def reserve(self, train, passengers, seat_option):
        return {"reservation_number": "R-STANDBY", "is_waiting": True}

    def cancel(self, reservation):
        StandbyRail.cancelled.append(reservation)
        return True


@pytest.mark.asyncio
async def test_standby_reservation_is_cancelled_and_macro_keeps_running(monkeypatch):
    """allow_standby=False면 예약대기로 잡힌 예약은 결제 전에 취소되고 매크로는
    계속 돌아야 한다 — success로 끝나면 안 된다."""
    StandbyRail.cancelled = []
    monkeypatch.setattr(task_manager, "Korail", StandbyRail)

    tm = task_manager.TaskManager()
    loop = asyncio.get_running_loop()
    discarded = asyncio.Event()

    async def on_event(task_id, data):
        if data.get("type") == "standby_discarded":
            discarded.set()

    task = _make_task(tm, on_event, loop)
    tm.start_task(task.task_id)

    await asyncio.wait_for(discarded.wait(), timeout=15)
    assert StandbyRail.cancelled, "standby reservation was not cancelled"
    assert task.status == "running", "standby must not count as success"

    tm.cancel_task(task.task_id)
    task._thread.join(timeout=2)


@pytest.mark.asyncio
async def test_standby_reservation_is_kept_when_allowed(monkeypatch):
    """allow_standby=True면 예약대기 결과도 그대로 success로 확정되어야 한다."""
    StandbyRail.cancelled = []
    monkeypatch.setattr(task_manager, "Korail", StandbyRail)

    tm = task_manager.TaskManager()
    loop = asyncio.get_running_loop()
    finished = asyncio.Event()

    async def on_event(task_id, data):
        if data.get("type") == "success":
            finished.set()

    task = _make_task(tm, on_event, loop, allow_standby=True)
    tm.start_task(task.task_id)

    await asyncio.wait_for(finished.wait(), timeout=15)
    task._thread.join(timeout=2)

    assert task.status == "success"
    assert not StandbyRail.cancelled
