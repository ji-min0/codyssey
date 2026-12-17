#!/bin/bash
# agent-leak-app 프로세스 하나의 메모리와 상태를 1초마다 기록한다. 프로세스가 사라지면 exit 1.

APP="agent-leak-app"
LOG_FILE="${AGENT_LOG_DIR:?}/monitor.log"
PAGE_BYTES=$(getconf PAGESIZE)

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S.%3N')] $*" | tee -a "$LOG_FILE"; }

# 프로세스가 사라졌거나 좀비(Z)면 실패를 반환한다
sample() {
    local stat
    read -ra stat 2>/dev/null < "/proc/$PID/stat" || return 1
    # 배열은 0부터라 man proc의 필드 번호보다 1 작다
    STATE=${stat[2]}
    THREADS=${stat[19]}
    RSS_MB=$((stat[23] * PAGE_BYTES / 1024 / 1024))
    [ "$STATE" != Z ]
}

# 앱은 부모(실행기)와 자식(실제 작업) 두 개로 뜬다. -n으로 나중에 생긴 자식을 고른다
PID=$(pgrep -n -x "$APP")
if [ -z "$PID" ]; then
    log "[ERROR] Process '$APP' is not running"
    exit 1
fi

while sleep 1; do
    sample || break
    log "PID:$PID RSS:${RSS_MB}MB THREADS:$THREADS STATE:$STATE"
done

log "[ERROR] Process '$APP' (PID:$PID) terminated"
exit 1
