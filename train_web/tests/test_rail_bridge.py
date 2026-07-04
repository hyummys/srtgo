"""Bridge wiring tests.

Purpose: mechanically pin the invariant that the KTX code path in
``app.rail_bridge`` *must* flow through ``KorailBypass`` (new-API client),
while the SRT path keeps using the unmodified ``srtgo.srt.SRT`` core.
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


def test_bridge_uses_srt_core():
    import app.rail_bridge as rb
    from srtgo.srt import SRT

    assert getattr(rb, "SRT", None) is SRT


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
                 "is_seat_available"):
        assert hasattr(rb, name), f"missing {name}"
    for meth in ("login", "search", "search_raw", "get_reservations",
                 "cancel", "pay", "client"):
        assert hasattr(rb.RailBridge, meth), f"RailBridge missing {meth}"


def test_railbridge_ktx_instance_builds_bypass_client():
    # Constructing a KTX bridge should not touch the network (auto_login is
    # only triggered inside .login()), but the class it will instantiate must
    # be KorailBypass. We verify the wiring without hitting the network.
    from app.rail.ktx_bypass import KorailBypass

    bridge = rail_bridge.RailBridge("KTX", "id", "pw")
    assert bridge.rail_type == "KTX"
    assert bridge.client is None  # not logged in yet
    # rail_bridge.Korail is what login() will call for the KTX branch.
    assert rail_bridge.Korail is KorailBypass
