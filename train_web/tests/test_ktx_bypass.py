import srtgo.ktx as ktx
from app.rail.ktx_bypass import KorailBypass, KORAIL_MOBILE_NEW


def test_patch_endpoints_rewrites_base_url():
    KorailBypass._patch_endpoints()
    for name, url in ktx.API_ENDPOINTS.items():
        assert url.startswith(KORAIL_MOBILE_NEW), f"{name}: {url}"


def test_kotlin_parity_constants():
    # Kotlin KtxClient.kt 기준값과 동일해야 함
    assert KORAIL_MOBILE_NEW == "https://www.korail.com/ebizweb/classes/com.korail.mobile"
    k = ktx.Korail.__new__(ktx.Korail)  # __init__ 없이 클래스 기본값 확인용
    # srtgo 코어 상수 (ktx.py:517-518)
    import inspect
    src = inspect.getsource(ktx)
    assert '"AD"' in src and '"260225001"' in src
