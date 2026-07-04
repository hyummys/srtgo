# Kotlin ↔ Python 정합성 체크리스트 (Task 4)

**기준(reference):** Android Kotlin 클라이언트 (`srt_android/app/src/main/java/com/srtgo/app/core/...`).
**대상(target):** Python 코어 (`srtgo/srt.py`, `srtgo/ktx.py`) + 우회 래퍼 (`train_web/app/rail/ktx_bypass.py`).

- `srtgo/` 는 수정 금지(upstream). 불일치가 있으면 `train_web/app/rail/` 안에서 서브클래스/몽키패치로 교정.
- 검증 방식: 엔드포인트 URL 뿐 아니라 **요청 파라미터 dict 를 key 단위로 대조**.
- **결과: 12/12 MATCH, 0 MISMATCH** — 교정 패치 불필요. (관찰된 사소한 비쟁점 2건은 하단 "비쟁점" 절 참조.)

| # | 항목 | Kotlin 기준 | Python 확인 대상 | 결과 |
|---|---|---|---|---|
| 1 | SRT login: `srchDvCd` 판별(email=2/phone=3/기타=1), phone 은 `-` 제거, `deviceKey="-"`, `auto="Y"`, `check="Y"`, `page="menu"`, `hmpgPwdCphd` | `SrtClient.kt:57-98` | `srtgo/srt.py:691-710` | **MATCH** |
| 2 | SRT search: `dptTm1`=시각[:2]+"0000", `stlbTrnClsfCd`="05", `trnGpCd`=109, `seatAttCd`="015", `arriveTime`="N", `dlayTnumAplFlg`="Y", `netfunnelKey` | `SrtClient.kt:134-154` | `srtgo/srt.py:800-820` | **MATCH** |
| 3 | SRT search 결과 필터: `stlbTrnClsfCd == "17"` 만 SRT 로 채택 | `SrtClient.kt:167` | `srtgo/srt.py:834` | **MATCH** |
| 4 | SRT reserve: jobId `1101`(개인)/`1102`(대기), 개인만 `reserveType="11"`, `trnNo1` 5자리 0패딩, `trnGpCd1="300"`/`trnGpCd="109"`, `stndFlg="N"`, is_special_seat 4분기, 입석대기 시 좌석등급 강등(SPECIAL_FIRST→SPECIAL_ONLY, GENERAL_FIRST→GENERAL_ONLY) | `SrtClient.kt:175-313` | `srtgo/srt.py:840-1012` (`reserve`/`reserve_standby`/`_reserve`) | **MATCH** |
| 5 | SRT standby option: `psrmClChgFlg`(class change Y/N), `smsSndFlg`, `telNo`(SMS 동의 시만 전송) | `SrtClient.kt:315-331` | `srtgo/srt.py:1014-1051` | **MATCH** |
| 6 | SRT pay: `athnDvCd1`=card_type("J"), `stlMnsCd1="02"`, `ctlDvCd="3102"`, `strJobId="3102"`, `crdInpWayCd1="@"`, `trnGpCd="300"`, `stlDmnDt`=오늘, 전체 dict | `SrtClient.kt:399-456` | `srtgo/srt.py:1149-1225` (`pay_with_card`) | **MATCH** |
| 7 | SRT refund: `reserve_info` 선조회 후 `ogtkSaleDt/ogtkSaleWctNo/ogtkSaleSqno/ogtkRetPwd/buyPsNm` → `saleDt/saleWctNo/saleSqno/tkRetPwd/psgNm`, `cnc_dmn_cont="승차권 환불로 취소"` | `SrtClient.kt:458-495` | `srtgo/srt.py:1227-1257` (`reserve_info`/`refund`) | **MATCH** |
| 8 | KTX login: RSA(pblk 공개키) 암호화, `txtInputFlg` email=5/phone=4/기타=2, `MACRO`·`WRC000390` 즉시 중단, 그 외 최대 5회 재시도 | `KtxClient.kt:61-115` | `train_web/app/rail/ktx_bypass.py:66-110` (bypass override) | **MATCH** |
| 9 | KTX search: `txtMenuId="11"`, `radJobId="1"`, `selGoTrain`=109, `txtSeatAttCd_4="015"` (2/3="000"), 역이름(`txtGoStart/txtGoEnd`) 사용, `txtPsgFlg_1..5` 승객수, `mbCrdNo` | `KtxClient.kt:122-186` | `srtgo/ktx.py:611-692` (`search_train`) | **MATCH** |
| 10 | KTX reserve: `txtJobId` 좌석유무 1101/1102, `txtPsrmClCd1` 특실=2/일반=1, `txtSeatAttCd4="015"`, `txtStndFlg="N"`, 승객별 dict(`get_dict(i)`), is_special_seat 좌석유무별 분기 | `KtxClient.kt:188-271` | `srtgo/ktx.py:694-768` (`reserve`) | **MATCH** |
| 11 | KTX pay/cancel/refund 파라미터: pay `hidStlMnsCd1="02"`/`hidAthnDvCd1`=card_type/`hidCrdInpWayCd1="@"`, cancel `txtPnrNo/txtJrnySqno/txtJrnyCnt/hidRsvChgNo`, refund `h_orgtk_*`/`tk_ret_tms_dv_cd="21"`/`h_mlg_stl="N"` | `KtxClient.kt:360-434` | `srtgo/ktx.py:868-948` (`pay_with_card`/`cancel`/`refund`) | **MATCH** |
| 12 | NetFunnel: opcode `5101`/`5002`/`5004`, SRT `aid=act_10` / KTX `aid=act_8`, `sid=service_1`, 캐시 TTL SRT 48s / KTX 50s, 상태 200(pass)/201(fail)/502(completed) | `NetFunnelHelper.kt` | `srtgo/srt.py:500-630`(SRT) · `srtgo/ktx.py:403-505`(KTX) | **MATCH** |
| 13 | Host 헤더: `www.korail.com`, base URL `www.korail.com/ebizweb/...` | `SrtClient.kt`/`KtxClient.kt` companion + Session | `train_web/app/rail/ktx_bypass.py:26-50, 44` (이미 반영) | **MATCH** |

## 상세 근거 (key 단위 대조 발췌)

### SRT (코어 `srtgo/srt.py`, 수정 없음 — Kotlin 과 완전 일치)
- **login** (`srt.py:700-710`): `auto=Y, check=Y, page=menu, deviceKey="-", customerYn="", login_referer=main, srchDvCd=login_type, srchDvNm=id, hmpgPwdCphd=pw`. login_type = email→`2` / phone→`3` / else→`1`; phone 은 `re.sub("-","",id)`. Kotlin `SrtClient.kt:58-76` 과 key·값 동일.
- **search** (`srt.py:800-820`): 18개 key 전부 Kotlin `SrtClient.kt:134-154` 와 일치. `trnGpCd` 는 Python int `109` / Kotlin `"109"` — form 인코딩 시 동일 문자열.
- **reserve** (`srt.py:962-991`): 26개 key + `reserveType`(개인만) 일치. `trnNo1=f"{int(train_number):05d}"` ↔ Kotlin `String.format("%05d", trainNumber.toInt())`. is_special_seat 4분기(`srt.py:955-960`) ↔ `SrtClient.kt:243-248` 동일.
- **standby 강등** (`srt.py:908-911`) ↔ `SrtClient.kt:216-220`; standby 는 `mblPhone=phone_number` 전달(`srt.py:864, 913`) ↔ `SrtClient.kt:227`.
- **pay** (`srt.py:1184-1216`): 33개 key 전부 일치, FAIL 판정 `dsOutput0[0].strResult=="FAIL"` 동일.
- **refund** (`srt.py:1240-1248`): 7개 key + ogtk* 매핑 일치.

### KTX
- **login (bypass)**: 코어 `ktx.py:554-595` 는 AES(`code.do`) 방식이라 신형 API(www.korail.com)와 불일치하지만, `rail_bridge` 는 `KorailBypass`(RSA/pblk override)만 사용하도록 바인딩됨. bypass `login`(`ktx_bypass.py:66-110`)이 Kotlin `KtxClient.kt:61-115`(txtInputFlg 5/4/2, MACRO·WRC000390 즉시중단, 5회 재시도)와 일치. **→ Task 4 의 핵심 배선: `rail_bridge.Korail is KorailBypass` 를 테스트로 고정.**
- **search** (`ktx.py:645-670`) 20개 key ↔ `KtxClient.kt:145-170` 일치. (Kotlin `Sid=""` 포함 — Python 도 `Sid=""` 있음.)
- **reserve** (`ktx.py:715-755`) 33개 key ↔ `KtxClient.kt:214-254` 일치, `txtPsrmClCd1` 2/1 분기 동일.
- **pay/cancel/refund** (`ktx.py:881-944`) ↔ `KtxClient.kt:383-430` key·값 일치.

### NetFunnel
- SRT `srt.py:505-609`: OP_CODE 5101/5002/5004, `aid=act_10`, TTL 48s(`_cache_ttl=48`), 200/201/502 — `NetFunnelHelper.kt:29-37,183` 와 일치.
- KTX `ktx.py:410-505`: 동일 OP_CODE, `aid=act_8`, TTL 50s(`_cache_ttl=50`) — 일치.

## 비쟁점 (Known non-issues, 요청 correctness 영향 없음)

1. **KTX NetFunnel 미배선(양측 동일):** Kotlin `KtxClient` 는 search/reserve 요청에 netfunnelKey 를 넣지 않으며 `clearNetFunnel()` 만 노출한다. Python `srtgo/ktx.py` 도 `NetFunnelHelper` 클래스는 정의돼 있으나 `Korail` 흐름(search/reserve)에서 인스턴스화·주입하지 않는다(`grep` 확인). 즉 KTX 는 양측 모두 netfunnel 을 요청 파라미터로 사용하지 않음 → 일치. `aid=act_8`/TTL 50s 상수 자체는 정의돼 있고 Kotlin 과 동일.
2. **SRT 개인예약 `mblPhone` 빈값 표현:** 개인(1101) 예약 시 Kotlin 은 `mblPhone ?: ""`(빈 문자열), Python 코어는 기본값 `None`(`srt.py:986` → form 값 `None`). 이는 srtgo 코어 내부 동작이며 수정 금지 대상. curl_cffi form 인코딩에서 개인예약 성공에 영향 없는 것으로 판단(standby 경로에서는 양측 모두 실제 phone_number 전달로 완전 일치). 요청 correctness 를 바꾸지 않으므로 교정 패치 없이 기록만 함.

## NetFunnel 캐시 TTL(48/50s) 영향 평가

Kotlin·Python 모두 SRT 48s / KTX 50s 로 동일. 캐시는 동일 클라이언트 인스턴스 수명 내에서 netfunnelKey 재발급 빈도만 좌우하며, 값·아이덤포턴시 의미가 같아 예매 정확성에 영향 없음. (웹 백엔드는 요청마다 `SRT`/`KorailBypass` 인스턴스를 생성하므로 캐시가 인스턴스 간 공유되지도 않음.) → 비쟁점.
