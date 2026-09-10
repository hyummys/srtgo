import srtgo.ktx as ktx
from app.rail.ktx_bypass import KorailBypass, KORAIL_MOBILE_NEW


def test_patch_endpoints_rewrites_base_url():
    KorailBypass._patch_endpoints()
    for name, url in ktx.API_ENDPOINTS.items():
        assert url.startswith(KORAIL_MOBILE_NEW), f"{name}: {url}"


def test_ticket_info_always_returns_a_2_tuple(monkeypatch):
    """srtgo/ktx.py의 ticket_info()는 좌석 정보가 비면 `[]` 또는 `None`을
    돌려주는데 reservations()는 무조건 2-튜플로 언패킹한다(ktx.py:835).
    KorailBypass가 반환값 모양을 정규화해서 예약 목록 조회가 죽지 않아야 한다."""
    client = KorailBypass.__new__(KorailBypass)  # 네트워크 없이 메서드만 검증

    for upstream_return in ([], None):
        monkeypatch.setattr(ktx.Korail, "ticket_info",
                            lambda self, rsv_id=None: upstream_return)
        seats, wct_no = client.ticket_info("R1")
        assert seats == []
        assert wct_no is None

    # 정상 응답은 그대로 통과시킨다
    monkeypatch.setattr(ktx.Korail, "ticket_info",
                        lambda self, rsv_id=None: (["SEAT"], "W1"))
    assert client.ticket_info("R1") == (["SEAT"], "W1")


def test_kotlin_parity_constants():
    # Kotlin KtxClient.kt 기준값과 동일해야 함
    assert KORAIL_MOBILE_NEW == "https://www.korail.com/ebizweb/classes/com.korail.mobile"
    k = ktx.Korail.__new__(ktx.Korail)  # __init__ 없이 클래스 기본값 확인용
    # srtgo 코어 상수 (ktx.py:517-518)
    import inspect
    src = inspect.getsource(ktx)
    assert '"AD"' in src and '"260225001"' in src
