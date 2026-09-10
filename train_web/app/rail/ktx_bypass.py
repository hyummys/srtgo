"""
Korail MACRO 우회 래퍼 + KTX 전용 CLI

srtgo/ktx.py의 Korail 클래스를 상속하여
- Base URL: smart.letskorail.com → www.korail.com/ebizweb
- 로그인: AES(code.do) → RSA(pblk 공개키)
나머지 기능(열차조회, 예매, 취소, 결제 등)은 그대로 동작.

실행: python korail_bypass.py
"""

import json
import re

from Crypto.PublicKey import RSA
from Crypto.Cipher import PKCS1_v1_5

import srtgo.ktx as ktx
from srtgo.ktx import (
    Korail,
    KorailError,
)

# ── KorailBypass 클래스 ─────────────────────────────────────────────

_ORIG_MOBILE = ktx.KORAIL_MOBILE
KORAIL_MOBILE_NEW = "https://www.korail.com/ebizweb/classes/com.korail.mobile"
PBLK_URL = "https://www.korail.com/ebizweb/tour/mypage/pwd_action/pblk"

_PATCHED_ENDPOINTS = {
    k: v.replace(_ORIG_MOBILE, KORAIL_MOBILE_NEW)
    for k, v in ktx.API_ENDPOINTS.items()
}

MAX_LOGIN_RETRIES = 5


class KorailBypass(Korail):
    """MACRO 우회 Korail 클라이언트. Korail과 동일한 인터페이스."""

    def __init__(self, korail_id, korail_pw, auto_login=True, verbose=False):
        self._patch_endpoints()
        super().__init__(korail_id, korail_pw, auto_login=False, verbose=verbose)
        self._session.headers["Host"] = "www.korail.com"
        if auto_login:
            self.login(korail_id, korail_pw)

    @staticmethod
    def _patch_endpoints():
        ktx.API_ENDPOINTS.update(_PATCHED_ENDPOINTS)

    def _get_rsa_key(self):
        r = self._session.get(PBLK_URL)
        j = json.loads(r.text)
        if j.get("strResult") != "SUCC" or not j.get("publicKeyModulus"):
            raise KorailError("RSA 공개키 획득 실패")
        modulus = int(j["publicKeyModulus"], 16)
        exponent = int(j["publicKeyExponent"], 16)
        return RSA.construct((modulus, exponent)), j["keyname"]

    def _enc_password_rsa(self, password):
        rsa_key, keyname = self._get_rsa_key()
        cipher = PKCS1_v1_5.new(rsa_key)
        return keyname, cipher.encrypt(password.encode("utf-8")).hex()

    def login(self, korail_id=None, korail_pw=None):
        if korail_id:
            self.korail_id = korail_id
        if korail_pw:
            self.korail_pw = korail_pw

        txt_input_flg = (
            "5" if re.match(r"[^@]+@[^@]+\.[^@]+", self.korail_id)
            else "4" if re.match(r"(\d{3})-(\d{3,4})-(\d{4})", self.korail_id)
            else "2"
        )

        for attempt in range(MAX_LOGIN_RETRIES):
            keyname, enc_pw = self._enc_password_rsa(self.korail_pw)
            data = {
                "Device": self._device,
                "Version": self._version,
                "Key": self._key,
                "txtMemberNo": self.korail_id,
                "txtPwd": enc_pw,
                "txtInputFlg": txt_input_flg,
                "idx": keyname,
            }
            r = self._session.post(ktx.API_ENDPOINTS["login"], data=data)
            self._log(r.text)
            j = json.loads(r.text)

            if j.get("strResult") == "SUCC" and j.get("strMbCrdNo"):
                self.membership_number = j["strMbCrdNo"]
                self.name = j["strCustNm"]
                self.email = j.get("strEmailAdr", "")
                self.phone_number = j.get("strCpNo", "")
                self._log(f"로그인 성공: {self.name} (멤버십번호: {self.membership_number}, 전화번호: {self.phone_number})")
                self.logined = True
                return True

            h_msg_cd = j.get("h_msg_cd", "")
            if "MACRO" in h_msg_cd:
                raise KorailError(j.get("h_msg_txt", "MACRO ERROR"), h_msg_cd)
            if h_msg_cd == "WRC000390":
                raise KorailError(j.get("h_msg_txt", "계정 잠김"), h_msg_cd)
            self._log(f"로그인 시도 {attempt + 1}/{MAX_LOGIN_RETRIES} 실패: {h_msg_cd}")

        self.logined = False
        raise KorailError("로그인 실패 (RSA 키 로테이션 재시도 초과)")

    def ticket_info(self, rsv_id=None):
        """좌석 조회 결과를 항상 (좌석목록, wct_no) 2-튜플로 정규화한다.

        srtgo/ktx.py의 원본은 좌석 정보가 비면 `[]` 또는 `None`을 돌려주는데,
        호출부인 reservations()는 무조건 2-튜플로 언패킹한다(ktx.py:835)
        → ValueError/TypeError로 예약 목록 조회 전체가 죽는다.
        srtgo/ 는 수정 금지이므로 여기서 반환값 모양만 맞춰준다.
        """
        result = super().ticket_info(rsv_id)
        if isinstance(result, tuple) and len(result) == 2:
            return result
        return [], None
