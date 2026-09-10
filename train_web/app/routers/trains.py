from fastapi import APIRouter, Depends, HTTPException

from ..models import SearchRequest
from ..database import get_setting, set_setting
from ..jwt_auth import get_current_user
from ..rail_bridge import RailBridge, STATIONS, build_passengers, TrainType

router = APIRouter(tags=["trains"])

RAIL = "KTX"


@router.get("/trains/stations")
async def get_stations():
    return {"stations": STATIONS}


@router.post("/trains/search")
async def search_trains(body: SearchRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    rail_id = await get_setting(RAIL, "id", user_id=uid)
    password = await get_setting(RAIL, "pass", user_id=uid)

    if not rail_id or not password:
        raise HTTPException(
            status_code=401,
            detail="코레일 로그인이 필요합니다. 설정에서 계정을 등록하세요.",
        )

    # Validate stations
    if body.departure not in STATIONS:
        raise HTTPException(status_code=400, detail=f"Invalid departure station: {body.departure}")
    if body.arrival not in STATIONS:
        raise HTTPException(status_code=400, detail=f"Invalid arrival station: {body.arrival}")
    if body.departure == body.arrival:
        raise HTTPException(status_code=400, detail="Departure and arrival stations must differ")

    passengers = build_passengers(body.passengers)

    # "KTX/KTX-산천만 검색" 옵션 — 무궁화/ITX 등 일반열차를 결과에서 뺀다
    options = await get_setting(RAIL, "options", user_id=uid)
    option_list = options.split(",") if options else []
    train_type = TrainType.KTX if "ktx" in option_list else None

    try:
        bridge = RailBridge(rail_id, password)
        await bridge.login()
        trains = await bridge.search(
            dep=body.departure,
            arr=body.arrival,
            date=body.date,
            time=body.time,
            passengers=passengers,
            train_type=train_type,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Search failed: {e}")

    # Save last search params as defaults
    await set_setting(RAIL, "departure", body.departure, user_id=uid)
    await set_setting(RAIL, "arrival", body.arrival, user_id=uid)
    await set_setting(RAIL, "date", body.date, user_id=uid)
    await set_setting(RAIL, "time", body.time, user_id=uid)

    return {"trains": trains}
