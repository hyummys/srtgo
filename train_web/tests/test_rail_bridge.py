"""Bridge wiring tests.

Purpose: mechanically pin the invariant that ``app.rail_bridge`` *must* flow
through ``KorailBypass`` (new-API client). Since the 2026-09 고속철도 통합 the
app is KTX-only — the SRT client is gone entirely.
"""
import os

os.environ["SRTGO_DB_PATH"] = "/tmp/train_test.db"
os.environ.setdefault("SRTGO_SECRET_KEY", "a" * 64)
os.environ.setdefault("SRTGO_JWT_SECRET", "b" * 64)

from app import rail_bridge  # noqa: E402


def test_bridge_uses_bypass_for_ktx():
    import app.rail_bridge as rb
    from app.rail.ktx_bypass import KorailBypass

    # The bridge module must bind the `Korail` name to KorailBypass so that
    # every KTX login/search/reserve/pay/cancel goes through the new API.
    assert getattr(rb, "Korail", None) is KorailBypass


def test_bridge_no_longer_binds_srt():
    """SRT 레일은 제거됐다 — 브리지에 SRT 클라이언트가 다시 딸려오면 실패."""
    import app.rail_bridge as rb

    assert not hasattr(rb, "SRT")


def test_bridge_does_not_bind_legacy_korail():
    import app.rail_bridge as rb
    from srtgo.ktx import Korail as LegacyKorail

    # Guard against a regression that re-imports the smart.letskorail.com
    # (old-API) Korail over the bypass.
    assert getattr(rb, "Korail", None) is not LegacyKorail


def test_railbridge_public_surface():
    # The consumed API for routers / task_manager (Task 5+).
    rb = rail_bridge
    for name in ("RailBridge", "build_passengers", "get_seat_option",
                 "is_seat_available", "format_seats", "STATIONS",
                 "DEFAULT_STATIONS"):
        assert hasattr(rb, name), f"missing {name}"
    for meth in ("login", "search", "search_raw", "get_reservations",
                 "cancel", "pay", "client"):
        assert hasattr(rb.RailBridge, meth), f"RailBridge missing {meth}"


# ---------------------------------------------------------------------------
# 예약대기 차단: is_seat_available()은 allow_standby=False(기본값)일 때
# 좌석이 없는 열차를 절대 통과시키면 안 된다. 이게 1차 방어선이고, 여기서
# 막으면 srtgo의 reserve()도 예약대기 분기(ktx.py:695)를 타지 않는다 —
# 그 분기가 우리가 넘긴 train 객체의 좌석 속성을 보기 때문이다.
# ---------------------------------------------------------------------------

class FakeKTXTrain:
    def __init__(self, general=False, special=False, standby=False):
        self._general, self._special, self._standby = general, special, standby

    def has_general_seat(self):
        return self._general

    def has_special_seat(self):
        return self._special

    def has_seat(self):
        return self._general or self._special

    def has_waiting_list(self):
        return self._standby


def test_standby_only_train_is_rejected_by_default():
    train = FakeKTXTrain(standby=True)
    for seat_type in ("GENERAL_FIRST", "GENERAL_ONLY", "SPECIAL_FIRST", "SPECIAL_ONLY"):
        assert rail_bridge.is_seat_available(train, seat_type) is False, \
            f"{seat_type}: 예약대기만 가능한 열차가 통과됨"


def test_standby_only_train_is_accepted_when_opted_in():
    assert rail_bridge.is_seat_available(
        FakeKTXTrain(standby=True), "GENERAL_FIRST", allow_standby=True) is True


def test_real_seat_is_still_accepted_with_standby_blocked():
    # 예약대기 차단이 정상 좌석 판정을 망가뜨리면 안 된다.
    assert rail_bridge.is_seat_available(FakeKTXTrain(general=True), "GENERAL_ONLY")
    assert rail_bridge.is_seat_available(FakeKTXTrain(special=True), "SPECIAL_ONLY")
    # 일반실만 남았는데 SPECIAL_ONLY를 요구하면 여전히 거절
    assert not rail_bridge.is_seat_available(FakeKTXTrain(general=True), "SPECIAL_ONLY")


# ---------------------------------------------------------------------------
# 좌석 정보 노출: KTX 예약 직렬화는 ktx.py가 이미 채워둔 Reservation.tickets
# (Seat 목록)을 프론트가 읽는 키로 흘려보내야 한다.
# ---------------------------------------------------------------------------

class FakeSeat:
    def __init__(self, car, seat, is_waiting=False):
        self.car, self.seat = car, seat
        self.seat_type = "일반실"
        self.passenger_type = "어른"
        self.price = 59800
        self.original_price = 59800
        self.discount = 0
        self.is_waiting = is_waiting


class FakeKTXReservation:
    def __init__(self, tickets):
        self.rsv_id = "R1"
        self.train_type_name = "KTX"
        self.train_no = "101"
        self.dep_date = "20260101"
        self.dep_time = "100000"
        self.dep_name = "서울"
        self.arr_time = "120000"
        self.arr_name = "부산"
        self.price = 119600
        self.seat_no_count = len(tickets)
        self.is_waiting = False
        self.tickets = tickets

    def __repr__(self):
        return "FakeKTXReservation"


def test_ktx_reservation_exposes_seat_numbers():
    data = rail_bridge.serialize_ktx_reservation(
        FakeKTXReservation([FakeSeat("3", "5A"), FakeSeat("3", "5B")])
    )
    assert [(t["car"], t["seat"]) for t in data["tickets"]] == [("3", "5A"), ("3", "5B")]
    assert data["tickets"][0]["seat_type"] == "일반실"


def test_ktx_reservation_without_seats_does_not_crash():
    rsv = FakeKTXReservation([])
    del rsv.tickets  # ticket_info()가 좌석을 못 채운 경우
    assert rail_bridge.serialize_ktx_reservation(rsv)["tickets"] == []


def test_format_seats():
    assert rail_bridge.format_seats([
        {"car": "3", "seat": "5A", "is_waiting": False},
        {"car": "3", "seat": "5B", "is_waiting": False},
    ]) == "3호차 5A, 3호차 5B"
    # 예약대기 좌석과 빈 좌석은 건너뛴다
    assert rail_bridge.format_seats([{"car": "3", "seat": "", "is_waiting": True}]) == ""
    assert rail_bridge.format_seats(None) == ""


def test_railbridge_ktx_instance_builds_bypass_client():
    # Constructing a bridge should not touch the network (auto_login is only
    # triggered inside .login()), but the class it will instantiate must be
    # KorailBypass. We verify the wiring without hitting the network.
    from app.rail.ktx_bypass import KorailBypass

    bridge = rail_bridge.RailBridge("id", "pw")
    assert bridge.client is None  # not logged in yet
    # rail_bridge.Korail is what login() will call.
    assert rail_bridge.Korail is KorailBypass


# ---------------------------------------------------------------------------
# 2026-09 고속철도 통합: 구 SRT 전용역이 코레일 KTX 역 목록에 들어와야 한다.
# (실제 코레일 ScheduleView 응답으로 조회 확인된 역들)
# ---------------------------------------------------------------------------

def test_merged_srt_stations_are_selectable_on_ktx():
    for station in ("수서", "동탄", "평택지제", "서대구", "공주",
                    "곡성", "구례구", "남원", "나주", "여천",
                    "진주", "창원", "물금"):
        assert station in rail_bridge.STATIONS, f"{station} 누락"


def test_stations_is_a_flat_list_without_duplicates():
    assert isinstance(rail_bridge.STATIONS, list)
    assert len(rail_bridge.STATIONS) == len(set(rail_bridge.STATIONS))
    # 기존 KTX 역도 그대로 남아 있어야 한다
    for station in ("서울", "부산", "강릉", "목포", "안동"):
        assert station in rail_bridge.STATIONS


def test_default_stations_are_all_valid():
    assert rail_bridge.DEFAULT_STATIONS
    for station in rail_bridge.DEFAULT_STATIONS:
        assert station in rail_bridge.STATIONS
