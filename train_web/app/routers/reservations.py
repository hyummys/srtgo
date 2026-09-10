from fastapi import APIRouter, Depends, HTTPException

from ..models import PayRequest
from ..database import get_setting, get_all_settings
from ..jwt_auth import get_current_user
from ..rail_bridge import RailBridge

router = APIRouter(tags=["reservations"])

RAIL = "KTX"
_LOGIN_REQUIRED = "코레일 로그인이 필요합니다. 설정에서 계정을 등록하세요."


async def _bridge(uid: int) -> RailBridge:
    rail_id = await get_setting(RAIL, "id", user_id=uid)
    password = await get_setting(RAIL, "pass", user_id=uid)
    if not rail_id or not password:
        raise HTTPException(status_code=401, detail=_LOGIN_REQUIRED)
    bridge = RailBridge(rail_id, password)
    await bridge.login()
    return bridge


@router.get("/reservations")
async def list_reservations(user: dict = Depends(get_current_user)):
    try:
        bridge = await _bridge(user["id"])
        reservations = await bridge.get_reservations()
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get reservations: {e}")

    return {"reservations": reservations}


@router.post("/reservations/pay")
async def pay_reservation(body: PayRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    card_settings = await get_all_settings("card", user_id=uid)
    if card_settings.get("ok") != "1":
        raise HTTPException(status_code=400, detail="Card not configured. Go to Settings.")

    try:
        bridge = await _bridge(uid)
        result = await bridge.pay(body.reservation_number, card_settings)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Payment failed: {e}")

    return {"status": "ok", "paid": result}


@router.delete("/reservations/{reservation_number}")
async def cancel_reservation(reservation_number: str, user: dict = Depends(get_current_user)):
    try:
        bridge = await _bridge(user["id"])
        result = await bridge.cancel(reservation_number)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Cancel failed: {e}")

    return {"status": "ok", "cancelled": result}
