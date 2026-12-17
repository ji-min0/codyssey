# [Bug] CPU Latency - CPU 부하가 50%를 넘자 보호 정책이 프로세스를 종료

## 1. Description (현상 설명)

| 항목 | 내용 |
|---|---|
| 언제 | 2026-12-16 14:15:22 부하 시작, 14:15:54 종료 (약 31초) |
| 어디서 | Docker 컨테이너(Ubuntu 22.04, arm64, 8코어), 일반 계정 `agent-admin` |
| 무엇이 | `agent-leak-app` (PID 3282) |
| 어떤 조건 | `CPU_MAX_OCCUPY=100`, `MEMORY_LIMIT=512`, `MULTI_THREAD_ENABLE=false` |
| 어떻게 | CPU 부하가 5%에서 54.33%까지 계단식으로 오른 뒤 프로세스가 종료됨 |
| 왜 | 부하가 약 50%를 넘어 앱의 CPU 보호 정책이 SIGTERM으로 종료함 |

재현 방법:

```bash
docker compose up -d --build
docker compose exec -e INTERVAL=0.1 -e MEMORY_LIMIT=512 -e CPU_MAX_OCCUPY=100 -e MULTI_THREAD_ENABLE=false agent /scripts/run.sh <실행 이름>
```

부하가 약 3초마다 0.1초 정도만 발생하므로 관제 간격을 0.1초로 줄여야 보인다. 1초 간격에서는 평균에 묻혀 최대 5% 정도로 기록된다([logs/probe-cpu/monitor.log](../logs/probe-cpu/monitor.log)).

## 2. Evidence & Logs (증거 자료)

### monitor.sh 관제 로그 ([logs/cpu-before/monitor.log](../logs/cpu-before/monitor.log) 중 CPU 급등 구간)

```
[2026-12-16 14:15:41.702] PID:3282 CPU:35.3% RSS:16MB THREADS:1 STATE:S CPU_TICKS:18 PORT:LISTEN
[2026-12-16 14:15:44.906] PID:3282 CPU:34.3% RSS:16MB THREADS:1 STATE:S CPU_TICKS:22 PORT:LISTEN
[2026-12-16 14:15:51.124] PID:3282 CPU:45.3% RSS:16MB THREADS:1 STATE:S CPU_TICKS:31 PORT:LISTEN
[2026-12-16 14:15:54.210] PID:3282 CPU:43.6% RSS:16MB THREADS:1 STATE:R CPU_TICKS:36 PORT:LISTEN
[2026-12-16 14:15:54.314] [ERROR] Process 'agent-leak-app' (PID:3282) terminated
```

### top 출력 ([logs/cpu-before/top.txt](../logs/cpu-before/top.txt), 0.1초 간격 중 최댓값)

```
    PID USER      PR  NI    VIRT    RES    SHR S  %CPU  %MEM     TIME+ COMMAND
   3282 agent-a+  30  10   23108  16840   8504 S  45.5   0.4   0:00.36 agent-l+
```

두 값 모두 시스템 전체가 아니라 PID 3282 하나의 사용률이고, 100%는 코어 1개를 모두 쓴 상태다.

### 프로그램 실행 로그 ([logs/cpu-before/app.out](../logs/cpu-before/app.out))

```
2026-12-16 14:15:22,927 [INFO] [CpuWorker] Started. Maximum CPU Limit: 100%
2026-12-16 14:15:44,779 [INFO] [CpuWorker] Current Load: 33.74%
2026-12-16 14:15:47,909 [INFO] [CpuWorker] Current Load: 39.47%
2026-12-16 14:15:51,032 [INFO] [CpuWorker] Current Load: 48.07%
2026-12-16 14:15:54,155 [INFO] [CpuWorker] Current Load: 54.33%
2026-12-16 14:15:54,261 [CRITICAL] [CpuWorker] CPU Threshold Violated! (54.33%).
```

종료 코드: `143` (128 + 15, SIGTERM으로 종료됨)

## 3. Root Cause Analysis (원인 분석)

**직접 원인: 설정한 상한(100%)이 보호 정책의 기준(약 50%)보다 높다.**
`CPU_MAX_OCCUPY`는 CpuWorker가 어디까지 부하를 올릴지 정하는 값이고, 종료 기준은 따로 있다. 100으로 두면 부하가 상한에 닿기 전에 종료 기준을 먼저 넘는다.

종료 기준이 약 50%라는 것은 같은 설정으로 세 번 실행해 추론했다. 시작 화면에도 `Limit: 100% [ WARNING: Recommend Under 50% ]`가 표시된다.

| 실행 | 종료 직전 부하 (생존) | 종료 시 부하 |
|---|---|---|
| `probe-cpu` | 49.89% | 59.52% |
| `probe-cpu-fine` | 43.67% | 50.39% |
| `cpu-before` | 48.07% | 54.33% |

**오류가 아니라 보호 조치라는 근거**

- 종료 직전 로그가 예외나 스택 트레이스가 아니라 정책 위반 메시지(`CPU Threshold Violated!`)다.
- 종료 코드가 SIGTERM(143)이다. 잘못된 메모리 접근이면 SIGSEGV(139), 처리되지 않은 Python 예외면 보통 1이 나온다.
- 이 실행에서는 관측 스크립트가 종료 신호를 보내지 않았고, 위반 로그 직후(약 0.05초)에 프로세스가 사라졌다.

과제 설명의 예시 문구 `WATCHDOG`은 이 버전의 로그에 나오지 않았다. 위 메시지와 종료 코드가 같은 역할의 증거다.

**관련 OS 동작**

- CPU 코어 하나는 한 순간에 스레드 하나만 실행한다. 리눅스 스케줄러는 실행 가능한 스레드에 CPU 시간을 나눠 준다.
- 한 프로세스가 CPU를 계속 요구하면 같은 코어의 다른 스레드는 실행 대기열에서 더 오래 기다린다. 이 대기 시간이 응답 지연으로 나타난다.
- 앱은 시작할 때 `nice=10`으로 자기 우선순위를 낮춘다(`[SafetyGuard] Process priority lowered`). CPU 경쟁이 있을 때 다른 프로세스보다 적은 시간을 받겠다는 설정이다.

이번 환경은 8코어이고 부하도 짧아서 다른 프로세스의 지연은 따로 측정하지 않았다. 위 설명은 일반적인 동작 원리다.

## 4. Workaround & Verification (조치 및 검증)

`CPU_MAX_OCCUPY`를 100에서 50으로 **낮추고** 나머지는 그대로 두었다.

| 항목 | Before | After |
|---|---|---|
| `CPU_MAX_OCCUPY` | 100 | 50 |
| 로그상 최대 부하 | 54.33% | 50.00% |
| monitor.sh 최대 CPU | 45.3% | 53.4% |
| 50% 도달 후 | 정책 위반으로 종료 | 부하를 5%까지 낮춘 뒤 다시 시작 |
| 생존 시간 | 약 31초 | 관측한 300초 동안 생존 |
| 종료 코드 | 143 (앱 스스로) | 관측 후 직접 종료 |
| 증거 | `logs/cpu-before` | `logs/cpu-after` |

```
2026-12-16 14:17:10,636 [INFO] [CpuWorker] Peak reached (50.00%). Starting cooldown...
2026-12-16 14:17:35,622 [INFO] [CpuWorker] Cooldown complete (5.00%). Resuming load increase...
```

300초 동안 50%에 5번 도달했지만 종료되지 않았다.

monitor.sh의 최댓값은 After가 오히려 높다. CPU 시간은 0.01초 단위로 집계되므로 0.1초 간격 측정에는 약 10%p의 오차가 있고, After에서는 메모리 작업도 함께 돌았다. 따라서 조치 효과는 순간 최댓값이 아니라 **종료 여부와 부하를 낮추는 동작**으로 판단했다.

**근본적 해결 제안**

- 시작할 때 `CPU_MAX_OCCUPY`가 종료 기준보다 높으면 경고만 하지 말고 실행을 거부하거나 값을 낮춘다.
- 기준을 한 번 넘었다고 바로 종료하지 말고, 연속으로 넘을 때만 종료한다.
