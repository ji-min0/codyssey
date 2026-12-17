#!/bin/bash
# agent-leak-app 프로세스 하나의 CPU/메모리를 주기적으로(기본 1초) 기록한다. 프로세스가 사라지면 exit 1.

APP="agent-leak-app"
LOG_FILE="${AGENT_LOG_DIR:?}/monitor.log"
: "${AGENT_PORT:?}"
# 1초보다 짧은 CPU 급등은 평균에 묻히므로 CPU 관측 때는 INTERVAL=0.1로 실행
INTERVAL="${INTERVAL:-1}"
TICKS_PER_SEC=$(getconf CLK_TCK)
PAGE_BYTES=$(getconf PAGESIZE)

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S.%3N')] $*" | tee -a "$LOG_FILE"; }

# 프로세스가 사라졌거나 좀비(Z)면 실패를 반환한다
sample() {
    local stat
    read -ra stat 2>/dev/null < "/proc/$PID/stat" || return 1
    # 배열은 0부터라 man proc의 필드 번호보다 1 작다
    STATE=${stat[2]}
    CPU_TICKS=$((stat[13] + stat[14]))
    THREADS=${stat[19]}
    RSS_MB=$((stat[23] * PAGE_BYTES / 1024 / 1024))
    NOW_US=${EPOCHREALTIME/./}
    [ "$STATE" != Z ]
}

# 앱은 부모(실행기)와 자식(실제 작업) 두 개로 뜬다. -n으로 나중에 생긴 자식을 고른다
PID=$(pgrep -n -x "$APP")
if [ -z "$PID" ]; then
    log "[ERROR] Process '$APP' is not running"
    exit 1
fi

sample
while sleep "$INTERVAL"; do
    prev_ticks=$CPU_TICKS
    prev_us=$NOW_US
    sample || break

    CPU=$(awk -v ticks=$((CPU_TICKS - prev_ticks)) -v hz="$TICKS_PER_SEC" -v us=$((NOW_US - prev_us)) \
        'BEGIN { printf "%.1f", (ticks / hz) / (us / 1000000) * 100 }')
    ss -tln "sport = :$AGENT_PORT" | grep -q LISTEN && PORT=LISTEN || PORT=CLOSED
    log "PID:$PID CPU:${CPU}% RSS:${RSS_MB}MB THREADS:$THREADS STATE:$STATE CPU_TICKS:$CPU_TICKS PORT:$PORT"
done

log "[ERROR] Process '$APP' (PID:$PID) terminated"
exit 1
