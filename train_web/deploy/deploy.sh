#!/bin/sh
# 맥에서 실행: ktx-train 코드를 home-wsl 로 올리고, 바뀐 게 있을 때만 서비스를 재시작한다.
#   sh train_web/deploy/deploy.sh -n   무엇이 바뀌는지만 보여준다 (서버 변경 없음)
#   sh train_web/deploy/deploy.sh      배포 (서버에서 sudo 비밀번호를 한 번 묻는다)
# git 으로 추적되는 파일만 올린다. DB, 키, .env, .venv 같은 운영 파일은 건드리지도 지우지도 않는다.
# (저장소에서 삭제한 파일은 서버에서 자동으로 지워지지 않는다. 필요하면 서버에서 직접 지운다.)
# 배포 전 서버에 DB 스냅샷 + 코드 tgz 를 ~/deploy-backups 에 남긴다 (본인만 읽기).
# 롤백: ssh home-wsl 'cd /home/james/projects/srtgo && tar -xzf ~/deploy-backups/ktx-train-<시각>.tgz' 후 재시작
set -eu
HOST=${HOST:-home-wsl}
REPO=/home/james/projects/srtgo          # 서버의 저장소 루트
PATHS="train_web srtgo"      # 올릴 경로 (저장소 루트 기준)
SVC=ktx-train            # systemd 서비스 이름
PORT=8773
DBS="train_web/data/train.db"          # 배포 전 스냅샷 뜰 SQLite (저장소 루트 기준)
REQ=train_web/requirements.txt            # 의존성 파일
VENV=train_web/.venv          # 서버의 가상환경
cd "$(git rev-parse --show-toplevel)"

# 커밋된 상태만 배포한다 (FORCE=1 로 무시)
if [ -n "$(git status --porcelain -- $PATHS)" ] && [ "${FORCE:-0}" != 1 ]; then
  echo "커밋 안 된 변경이 있습니다. 커밋하거나 FORCE=1 로 실행하세요." >&2; git status --short -- $PATHS >&2; exit 1
fi
echo "배포 대상: $(git log -1 --format='%h %s')"
[ "$(git rev-parse HEAD)" = "$(git rev-parse '@{u}' 2>/dev/null || true)" ] || echo "주의: 이 커밋은 GitHub 에 push 되지 않았습니다." >&2

# 배포 스크립트, 테스트, 문서만 바뀐 경우엔 재시작하지 않도록 목록에서 뺀다. 내용이 같으면 건드리지 않는다(-c).
files() { git ls-files -z -- $PATHS ':(exclude,glob)**/deploy/**' ':(exclude,glob)**/tests/**' ':(exclude,glob)**/docs/**' ':(exclude,glob)**/*.md'; }
push() { # rsync 실패나 빈 목록을 "변경 없음"으로 착각하지 않도록 따로 검사한다
  OUT=$(files | rsync -ac -i --from0 --files-from=- "$@" ./ "$HOST:$REPO/" 2>&1) || { echo "rsync 실패: $OUT" >&2; return 1; }
  printf '%s\n' "$OUT" | grep -E '^([<>]f|\*deleting)' || true
}
[ "$(files | tr -cd '\0' | wc -c)" -gt 0 ] || { echo "올릴 파일 목록이 비었습니다 (경로 설정 확인)." >&2; exit 1; }

if [ "${1:-}" = "-n" ]; then
  OUT=$(push -n); [ -n "$OUT" ] && echo "$OUT" || echo "변경 없음"; exit 0
fi

TS=$(date +%Y%m%d-%H%M%S)
ssh -o BatchMode=yes "$HOST" "set -e; umask 077; mkdir -p ~/deploy-backups; cd $REPO
  for d in $DBS; do sqlite3 \$d \".backup \$HOME/deploy-backups/$SVC-$TS-\$(basename \$d)\"; done
  git ls-files -z -- $PATHS | tar --null -czf \$HOME/deploy-backups/$SVC-$TS.tgz -T -"
echo "백업: ~/deploy-backups/$SVC-$TS.*"

CHANGES=$(push)
[ -n "$CHANGES" ] && echo "$CHANGES" || { echo "변경 없음, 재시작하지 않습니다."; exit 0; }

# 이미 설치된 패키지는 올리지 않는다 (-U 없음)
ssh -o BatchMode=yes "$HOST" "cd $REPO && $VENV/bin/pip install -q -r $REQ"

ssh -t "$HOST" "sudo systemctl restart $SVC"
for i in 1 2 3 4 5 6 7 8; do
  CODE=$(ssh -o BatchMode=yes "$HOST" "curl -s -o /dev/null -w %{http_code} -m 3 http://127.0.0.1:$PORT/" || true)
  [ "$CODE" = 200 ] && { echo "정상: http=200"; exit 0; }
  sleep 2
done
echo "경고: 재시작 후 응답이 200 이 아닙니다(마지막 $CODE). 위 롤백 방법으로 되돌리세요." >&2; exit 1
