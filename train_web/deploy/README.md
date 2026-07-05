# 배포: srtgo-train (systemd + cloudflared)

`train_web`는 `uvicorn app.server:make_app --factory --host 127.0.0.1 --port 8773`로 실행되는
FastAPI 앱(API + PWA 정적 서빙)이다. 아래는 이 앱을 systemd 상주 서비스로 등록하고
`https://train.james-seo.com`으로 외부 공개하기 위해 **사용자가 직접(sudo 필요) 실행해야 하는**
절차다. Claude Code는 헤드리스 서버에서 대화형 sudo를 실행할 수 없으므로 이 단계들은
자동화되지 않았다.

## 사전 완료 사항 (Claude Code가 이미 수행함)

- `train_web/deploy/srtgo-train.service` 유닛 파일 작성 (본 디렉터리)
- `/home/james/.cloudflared/config.yml`에 `train.james-seo.com → http://127.0.0.1:8773`
  ingress 규칙 추가 (백업: `config.yml.bak-<timestamp>`), `cloudflared tunnel ingress validate` 통과
- DNS 라우트 등록: `cloudflared tunnel route dns bomicheck train.james-seo.com` (CNAME 생성됨)
- 로컬 sanity check: uvicorn을 8773 포트에서 기동 → `/api/health` = `{"status":"ok"}`,
  `/` = 200 HTML 확인 후 프로세스 정상 종료
- 백엔드 테스트: `pytest tests/` → 18 passed

## 사용자가 직접 실행해야 할 절차 (sudo 필요)

```bash
# 1. systemd 유닛 파일을 시스템 경로로 복사
sudo cp /home/james/projects/srtgo/train_web/deploy/srtgo-train.service /etc/systemd/system/

# 2. systemd에 새 유닛 인식시키기
sudo systemctl daemon-reload

# 3. srtgo-train 서비스 활성화 + 즉시 기동
sudo systemctl enable --now srtgo-train

# 4. cloudflared 재시작 (config.yml 변경사항 반영 — 재시작 전까지는 적용 안 됨)
sudo systemctl restart cloudflared
```

## 종단 검증 (4단계 완료 후)

```bash
# 서비스 상태 확인 — 둘 다 active 여야 함
systemctl is-active srtgo-train cloudflared

# 헬스체크 — {"status":"ok"} 기대
curl -s https://train.james-seo.com/api/health

# 홈페이지 — 200 HTML 기대
curl -s -o /dev/null -w '%{http_code}\n' https://train.james-seo.com/
```

정상 동작 확인 후 휴대폰 브라우저에서 `https://train.james-seo.com` 접속 →
회원가입/로그인 → "홈 화면에 추가"로 PWA 설치까지 확인.

## 트러블슈팅

- `systemctl status srtgo-train`으로 기동 실패 로그 확인. `WorkingDirectory`,
  `.venv/bin/uvicorn` 경로, `train_web/.env`(SRTGO_SECRET_KEY 등) 존재 여부 점검.
- `journalctl -u srtgo-train -f`로 실시간 로그 확인.
- `cloudflared` 재시작 후에도 404가 뜨면 `cloudflared tunnel ingress validate --config
  /home/james/.cloudflared/config.yml` 이 아니라
  `cloudflared tunnel --config /home/james/.cloudflared/config.yml ingress validate`
  형태로(옵션 위치 주의) 재검증하고, `journalctl -u cloudflared -f`로 라우팅 로그 확인.
- 포트 8773은 이 호스트에서 다른 서비스(8765~8772 등)와 겹치지 않는 것으로 사전 확인됨.
- DNS는 이미 등록되어 있으므로(`cloudflared tunnel route dns` 완료), 위 sudo 단계
  (systemd 등록 + cloudflared 재시작)를 실행하기 **전까지는** `https://train.james-seo.com`
  접속 시 502/404가 뜨는 것이 정상이다. sudo 단계 완료 후에도 계속되면 위 항목을 점검할 것.

## PWA 캐시 동작 (중요)

`static/sw.js`는 앱 셸(`/`, `/index.html`, `/app.js`, `/style.css`)에 대해
**network-first** 전략을 쓴다: 매 요청마다 네트워크를 우선 시도하고, 성공하면 캐시를
갱신하며, 오프라인일 때만 캐시로 폴백한다. 즉 `static/` 아래 파일을 배포하면 설치된
PWA도 다음 접속 시(온라인 상태라면) 바로 새 버전을 받는다. 아이콘/매니페스트는
자주 바뀌지 않으므로 여전히 cache-first다.

**주의:** 이 network-first 전략이 유지되는 한 `CACHE_NAME`을 매번 올릴 필요는 없다.
다만 `sw.js` 자체를 수정하는 경우(캐시 전략 변경 등)는 브라우저가 바이트 단위로
변경을 감지해 새 서비스워커를 설치하므로 별도 조치가 필요 없다. `/api`와 `/ws`는
서비스워커가 항상 network-only로 우회한다(캐시되지 않음).

## 파일 목록

- `srtgo-train.service` — systemd 유닛 정의 (User=james, Restart=always)
- 이 파일(`README.md`) — 배포 체크리스트
