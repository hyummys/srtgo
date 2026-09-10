"""
Adapter layer that wraps srtgo/ktx.py for async web use.
Does NOT modify the original modules.

2026-09 고속철도 통합 이후 이 앱은 KTX(코레일) 단일 레일만 다룬다.
구 SRT 노선(수서/동탄/평택지제 등)도 코레일 API에서 KTX 열차로 예매되며,
app.srail.or.kr 쪽 SRT API는 더 이상 조회가 되지 않는다.
"""
from __future__ import annotations

import sys
import asyncio
from pathlib import Path

# Add project root so `from srtgo.xxx import ...` works
_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

# KTX switched to the new-API bypass client. KorailBypass has the same
# interface as srtgo.ktx.Korail, so bind it under the `Korail` name to keep
# every KTX code path in this module flowing through the bypass.
from app.rail.ktx_bypass import KorailBypass as Korail

from srtgo.ktx import (
    KorailError,
    Train as KTXTrain,
    Reservation as KTXReservation,
    Ticket as KTXTicket,
    Seat as KTXSeat,
    ReserveOption,
    TrainType,
    AdultPassenger,
    ChildPassenger,
    SeniorPassenger,
    Disability1To3Passenger,
    Disability4To6Passenger,
)

from srtgo.srtgo import STATIONS as _UPSTREAM_STATIONS

# upstream(srtgo/) 역 목록에 빠진 역을 여기서 보강한다.
# srtgo/ 는 수정 금지이므로 복사본을 만들어 확장한다.
# KTX 조회는 역 코드가 아니라 역명 문자열을 그대로 코레일에 보내므로(ktx.py: txtGoStart)
# 이름만 추가하면 동작한다. 아래 역들은 모두 실제 코레일 ScheduleView 응답으로
# 조회가 확인된 것들이다.
EXTRA_STATIONS = [
    "안동",       # 중앙선 KTX-이음 (청량리~안동)
    # 2026-09 고속철도 통합: 구 SRT 전용역이 코레일 KTX로 편입됐다.
    # (수서 h_dpt_rs_stn_cd=0551, 열차는 KTX-산천 3xx/6xx로 조회된다)
    "수서", "동탄", "평택지제", "서대구",
    "공주", "곡성", "구례구", "남원", "나주", "여천",
    "진주", "창원", "물금",
]

STATIONS: list[str] = _UPSTREAM_STATIONS["KTX"] + [
    s for s in EXTRA_STATIONS if s not in _UPSTREAM_STATIONS["KTX"]
]

DEFAULT_STATIONS: list[str] = ["서울", "수서", "대전", "동대구", "부산"]


# --- Serialization helpers ---

def serialize_ktx_train(train: KTXTrain) -> dict:
    dep_h, dep_m = train.dep_time[0:2], train.dep_time[2:4]
    arr_h, arr_m = train.arr_time[0:2], train.arr_time[2:4]
    duration = (int(arr_h) * 60 + int(arr_m)) - (int(dep_h) * 60 + int(dep_m))
    if duration < 0:
        duration += 24 * 60
    return {
        "train_name": train.train_type_name,
        "train_number": train.train_no,
        "dep_date": train.dep_date,
        "dep_time": train.dep_time,
        "dep_station": train.dep_name,
        "arr_time": train.arr_time,
        "arr_station": train.arr_name,
        "general_seat_state": "예약가능" if train.has_general_seat() else "매진",
        "special_seat_state": "예약가능" if train.has_special_seat() else "매진",
        "general_available": train.has_general_seat(),
        "special_available": train.has_special_seat(),
        "standby_available": train.has_waiting_list(),
        "duration_minutes": duration,
        "display": repr(train),
    }


def serialize_ktx_seat(seat: KTXSeat) -> dict:
    """KTX 좌석(호차/좌석번호) 직렬화."""
    return {
        "car": seat.car,
        "seat": seat.seat,
        "seat_type": seat.seat_type,
        "passenger_type": seat.passenger_type,
        "price": seat.price,
        "original_price": seat.original_price,
        "discount": seat.discount,
        "is_waiting": seat.is_waiting,
    }


def serialize_ktx_reservation(rsv: KTXReservation) -> dict:
    # ktx.py: reservations()가 Reservation.tickets 에 Seat 목록을 채워준다
    # (ticket_info() 호출). 좌석 정보를 프론트에 그대로 흘려보낸다.
    tickets = [serialize_ktx_seat(s) for s in (getattr(rsv, "tickets", None) or [])]
    return {
        "reservation_number": rsv.rsv_id,
        "train_name": rsv.train_type_name,
        "train_number": rsv.train_no,
        "dep_date": rsv.dep_date,
        "dep_time": rsv.dep_time,
        "dep_station": rsv.dep_name,
        "arr_time": rsv.arr_time,
        "arr_station": rsv.arr_name,
        "total_cost": rsv.price,
        "seat_count": rsv.seat_no_count,
        "paid": False,
        "is_waiting": rsv.is_waiting,
        "payment_date": getattr(rsv, "buy_limit_date", ""),
        "payment_time": getattr(rsv, "buy_limit_time", ""),
        "is_ticket": getattr(rsv, "is_ticket", False),
        "tickets": tickets,
        "display": repr(rsv),
    }


def serialize_ktx_ticket(ticket: KTXTicket) -> dict:
    return {
        "reservation_number": ticket.pnr_no,
        "train_name": ticket.train_type_name,
        "train_number": ticket.train_no,
        "dep_date": ticket.dep_date,
        "dep_time": ticket.dep_time,
        "dep_station": ticket.dep_name,
        "arr_time": ticket.arr_time,
        "arr_station": ticket.arr_name,
        "total_cost": ticket.price,
        "seat_count": ticket.seat_no_count,
        "paid": True,
        "is_waiting": False,
        "payment_date": "",
        "payment_time": "",
        "is_ticket": True,
        "tickets": [{
            "car": ticket.car_no,
            "seat": ticket.seat_no,
            "seat_type": "",
            "passenger_type": "",
            "price": ticket.price,
            "original_price": 0,
            "discount": 0,
            "is_waiting": False,
        }],
        "display": repr(ticket),
    }


def format_seats(tickets: list[dict] | None) -> str:
    """직렬화된 티켓 목록 -> "3호차 5A, 3호차 5B" 같은 사람이 읽는 좌석 문자열.

    예약대기 좌석(좌석번호 없음)과 호차/좌석이 비어있는 항목은 건너뛴다.
    """
    parts = []
    for t in tickets or []:
        if t.get("is_waiting"):
            continue
        car, seat = t.get("car"), t.get("seat")
        if not car or not seat:
            continue
        parts.append(f"{car}호차 {seat}")
    return ", ".join(parts)


# --- Passenger builders ---

def build_passengers(passengers: dict) -> list:
    """Build passenger list from dict like {"adult": 1, "child": 0, ...}"""
    result = []
    adult = passengers.get("adult", 1)
    child = passengers.get("child", 0)
    senior = passengers.get("senior", 0)
    d1to3 = passengers.get("disability1to3", 0)
    d4to6 = passengers.get("disability4to6", 0)

    total = adult + child + senior + d1to3 + d4to6
    if total == 0:
        adult = 1

    if adult > 0:
        result.append(AdultPassenger(adult))
    if child > 0:
        result.append(ChildPassenger(child))
    if senior > 0:
        result.append(SeniorPassenger(senior))
    if d1to3 > 0:
        result.append(Disability1To3Passenger(d1to3))
    if d4to6 > 0:
        result.append(Disability4To6Passenger(d4to6))

    if not result:
        result = [AdultPassenger(1)]

    return result


def get_seat_option(seat_type: str):
    """Convert seat_type string to ReserveOption."""
    mapping = {
        "GENERAL_FIRST": ReserveOption.GENERAL_FIRST,
        "GENERAL_ONLY": ReserveOption.GENERAL_ONLY,
        "SPECIAL_FIRST": ReserveOption.SPECIAL_FIRST,
        "SPECIAL_ONLY": ReserveOption.SPECIAL_ONLY,
    }
    return mapping.get(seat_type, ReserveOption.GENERAL_FIRST)


def is_seat_available(train, seat_type_str: str,
                      allow_standby: bool = False) -> bool:
    """Replicates _is_seat_available from srtgo.py without modifying it.

    allow_standby=False (기본값)이면 예약대기(standby)는 "자리 있음"으로 치지
    않는다. 실제 좌석이 있는 열차만 통과시키면 srtgo의 reserve()도 예약대기
    분기를 타지 않는다 — ktx.py:695가 우리가 넘긴 train 객체의 좌석 속성으로
    분기하기 때문이다.
    """
    seat_type = get_seat_option(seat_type_str)
    if not train.has_seat():
        return train.has_waiting_list() if allow_standby else False
    if seat_type in (ReserveOption.GENERAL_FIRST, ReserveOption.SPECIAL_FIRST):
        return train.has_seat()
    if seat_type == ReserveOption.GENERAL_ONLY:
        return train.has_general_seat()
    return train.has_special_seat()


# --- RailBridge class ---

class RailBridge:
    """Wraps the Korail (KTX) client for async web use."""

    def __init__(self, user_id: str, password: str, verbose: bool = False):
        self._client = None
        self._user_id = user_id
        self._password = password
        self._verbose = verbose

    async def login(self) -> dict:
        def _do():
            client = Korail(self._user_id, self._password, verbose=self._verbose)
            if not client.logined:
                raise KorailError("로그인 실패: 아이디 또는 비밀번호를 확인하세요")
            return client, {
                "name": getattr(client, "name", ""),
                "membership_number": getattr(client, "membership_number", ""),
                "phone_number": getattr(client, "phone_number", ""),
            }
        self._client, info = await asyncio.to_thread(_do)
        return info

    @property
    def client(self):
        return self._client

    async def search(self, dep: str, arr: str, date: str, time: str,
                     passengers: list, train_type=None) -> list[dict]:
        trains = await self.search_raw(dep, arr, date, time, passengers, train_type)
        return [serialize_ktx_train(t) for t in trains]

    async def search_raw(self, dep: str, arr: str, date: str, time: str,
                         passengers: list, train_type=None):
        """Returns raw train objects (for macro use)."""
        def _do():
            kwargs = {}
            if train_type is not None:
                kwargs["train_type"] = train_type
            return self._client.search_train(
                dep=dep, arr=arr, date=date, time=time,
                passengers=passengers,
                include_no_seats=True,
                include_waiting_list=True,
                **kwargs,
            )
        return await asyncio.to_thread(_do)

    async def get_reservations(self) -> list[dict]:
        def _do():
            results = []
            reservations = self._client.reservations()
            tickets = self._client.tickets()
            for t in tickets:
                results.append(serialize_ktx_ticket(t))
            for r in reservations:
                r.is_ticket = False
                results.append(serialize_ktx_reservation(r))
            return results
        return await asyncio.to_thread(_do)

    async def cancel(self, reservation_number: str) -> bool:
        def _do():
            reservations = self._client.reservations()
            for r in reservations:
                if r.rsv_id == reservation_number:
                    return self._client.cancel(r)
            tickets = self._client.tickets()
            for t in tickets:
                if t.pnr_no == reservation_number:
                    return self._client.refund(t)
            raise ValueError(f"Reservation {reservation_number} not found")
        return await asyncio.to_thread(_do)

    async def pay(self, reservation_number: str, card_info: dict) -> bool:
        def _do():
            birthday = card_info.get("birthday", "")
            card_type = "J" if len(birthday) == 6 else "S"

            reservations = self._client.reservations()
            for r in reservations:
                if r.rsv_id == reservation_number:
                    return self._client.pay_with_card(
                        r,
                        card_info["number"],
                        card_info["password"],
                        birthday,
                        card_info["expire"],
                        0,
                        card_type,
                    )
            raise ValueError(f"Reservation {reservation_number} not found")
        return await asyncio.to_thread(_do)
