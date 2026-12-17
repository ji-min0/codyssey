#!/bin/bash
# 사용법: MEMORY_LIMIT=.. CPU_MAX_OCCUPY=.. MULTI_THREAD_ENABLE=.. run.sh <실행 이름>
# 앱과 monitor.sh를 함께 실행하고 logs/<실행 이름>/에 기록한다. Ctrl+C로 중단
set -e
APP="agent-leak-app"
name="${1:?사용법: run.sh <실행 이름>}"
settings="CPU_MAX_OCCUPY=${CPU_MAX_OCCUPY:?}
MEMORY_LIMIT=${MEMORY_LIMIT:?}
MULTI_THREAD_ENABLE=${MULTI_THREAD_ENABLE:?}"

if pgrep -x "$APP" >/dev/null; then
    echo "${APP}이 이미 실행 중입니다. 먼저 종료하세요: pkill -x $APP" >&2
    exit 1
fi

export AGENT_LOG_DIR="/logs/$name"
mkdir "$AGENT_LOG_DIR"   # 이미 있으면 실패: 이전 증거를 덮어쓰지 않는다
echo "$settings" > "$AGENT_LOG_DIR/env.txt"

"$AGENT_HOME/$APP" > "$AGENT_LOG_DIR/app.out" 2>&1 &
app_pid=$!
trap 'pkill -x "$APP" || true' EXIT
sleep 1   # shortcut: 자식 프로세스가 1초 안에 뜬다고 가정, 더 느린 환경이면 자식이 생길 때까지 기다리게 변경
"$(dirname "$0")/monitor.sh" || true

code=0
wait "$app_pid" || code=$?
echo "app exit code: $code" | tee -a "$AGENT_LOG_DIR/env.txt"
